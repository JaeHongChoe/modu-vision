"""A photo that was drawn to be judged without the answer of the model gives that answer to nobody, at no address, until it
is decided (R434): the list of the inspection, the picture with its marks, and a map of the same picture elsewhere."""
import hashlib
import json

import pytest

from backend.api.v2 import decision_records, explanation_access, explanations, inspection, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, saved_result
from backend.tests.photo_shown import look
from backend.tests.test_crosscheck_verdict import decide, stand_in, terminal
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import undo
from backend.tests.test_review_claude_explain_2026_12_22 import join
from backend.tests.test_review_pace_2026_12_20 import act, second_item
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

BOX = dict(x=48, y=4, w=20, h=12)   # on the dark quarter of the upright picture: a red line shows there
MARKS = ("/photos/1/image", "/photos/1/view/base.jpg", "/photos/1/view/0/0/0.jpg")
SAID = ("prediction", "confidence", "defectScore", "boxes", "regions", "readings", "candidates", "heatmapUrl", "explanationUrl",
        "passHoldReason", "photoScore")
REASON = explanations.REASONS["blind_sample"]


def sample(saved, stream="audit"):
    reason = "audit_sample" if stream == "audit" else "low_confidence"
    return dict(prediction=saved, confidence=.98, verdict="REVIEW", reason=reason, boxes=[dict(BOX, cls=saved, confidence=.98)],
                regions=[dict(BOX, cls=saved)],
                fieldAssignment=dict(key=json.dumps([JOB, 1]), config=dict(modelId=JOB), bundle="b", group=None, stream=stream,
                                     excluded=False, wouldPass=True, photoScore=.98, rejected=False, reason=reason))


@pytest.fixture
def drawn(team, monkeypatch):  # noqa: F811
    """An inspection with one photo, and the evaluation of the same picture. ``send(stream)`` inspects it."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, path, saved, evaluation = saved_result(app.state.core, owner, monkeypatch, "rotation")
    base = evaluation.split("/models/")[0]
    other = join(app, owner, base, "inspector")

    def send(stream="audit"):
        with monkeypatch.context() as patch:
            stand_in(patch, lambda _: sample(saved, stream))
            sent = owner.post(f"{base}/models/{JOB}/inspections/upload",
                              files=[("files", ("quadrants.png", path.read_bytes(), "image/png"))])
            run = f"{base}/inspections/{sent.raise_for_status().json()['id']}"
            return run, terminal(owner, run)

    yield owner, other, base, project, evaluation, path, send
    other.close()


def shown(person, run):
    """The photo in both lists, and whether an address of its picture paints what the model marked."""
    lists = [person.get(run + name).raise_for_status().json()["items"][0] for name in ("/photos", "/rows")]
    painted = [person.get(run + mark, params=dict(overlay=True)).raise_for_status().content
               != person.get(run + mark, params=dict(overlay=False)).raise_for_status().content for mark in MARKS]
    return lists, painted


def says_nothing(person, run, evaluation):
    lists, painted = shown(person, run)
    for row in lists:
        assert not {name: row[name] for name in SAID if row.get(name)}, row
        assert not {"wouldPass", "photoScore", "rejected"} & row["fieldAssignment"].keys(), row
        assert row["fieldAssignment"]["stream"] == "audit" and row["reason"] == "audit_sample"
        assert row["overlayPreviewUrl"] == row["previewUrl"]
    assert painted == [False] * 3
    meta = person.get(evaluation).raise_for_status().json()
    assert (meta["available"], meta["reasonCode"], meta["reason"], meta["target"]) == (False, "blind_sample", REASON, None)
    refused = person.get(evaluation + "/map.png")
    assert (refused.status_code, refused.json()["message"]) == (422, REASON), refused.text


def says_all(person, run, evaluation):
    lists, painted = shown(person, run)
    for row in lists:
        assert row["prediction"] and row["regions"] and row["boxes"] and row["fieldAssignment"]["wouldPass"] is True, row
        assert row["overlayPreviewUrl"] != row["previewUrl"]
    assert painted == [True] * 3
    assert person.get(evaluation).raise_for_status().json()["available"]


def test_nobody_gets_the_answer_before_the_photo_is_decided_and_everybody_after(drawn):
    owner, other, _, _, evaluation, _, send = drawn
    assert owner.get(evaluation).json()["available"]
    run, summary = send()
    for person in (owner, other):
        says_nothing(person, run, evaluation)
    answer = decide(other, run, summary, 1, "NG", 0).raise_for_status().json()
    assert answer["prediction"]
    for person in (owner, other):
        says_all(person, run, evaluation)
    undone = undo(other, run, summary, 1).raise_for_status().json()
    assert not undone.get("prediction")
    for person in (owner, other):
        says_nothing(person, run, evaluation)


def test_the_first_word_of_two_decides_no_sample(drawn):
    owner, other, base, _, evaluation, _, send = drawn
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    run, summary = send()
    answer = decide(owner, run, summary, 1, "OK", 0).raise_for_status().json()
    assert not answer.get("prediction")
    for person in (owner, other):
        says_nothing(person, run, evaluation)
    item = second_item(other, base)
    act(other, base, item, "claim").raise_for_status()
    look(other, run, 1)
    act(other, base, item, "decide", verdict="OK", visibleMs=900, note="사진 전체 확인").raise_for_status()
    says_all(owner, run, evaluation)


def test_a_photo_outside_the_sample_is_shown_as_before_and_asks_nothing(drawn, monkeypatch):
    owner, other, _, _, evaluation, _, send = drawn
    run, _ = send("held")
    monkeypatch.setattr(inspection, "undecided_samples", lambda *_: pytest.fail("asked for a photo that is no sample"))
    for person in (owner, other):
        says_all(person, run, evaluation)


@pytest.mark.parametrize("found,free", [
    (dict(verdict="재검"), False), (dict(verdict="불합격", humanVerdict="NG"), True),
    (dict(verdict="재검", humanVerdict="OK", lineSecondCheck=dict(state="pending", first="admin")), False)])
def test_a_sample_from_the_line_holds_the_map_of_its_picture(drawn, found, free):
    owner, _, _, project, evaluation, _, _ = drawn
    original, = (store.v2_dir(project) / "originals").glob("*/*")   # the frozen copy is another file: it stands upright
    data = original.read_bytes()
    for picture in (dict(photoPixels=inspection.carry.pixel_identity(data)), dict(photoHash=hashlib.sha256(data).hexdigest())):
        body = dict(source="api", humanVerdict=None, fieldAssignment=dict(stream="audit", wouldPass=True), **picture) | found
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("insert or replace into mes.decisions values('line-1','2026-12-29T00:00:00+00:00',?)", (json.dumps(body),))
        said = owner.get(evaluation).raise_for_status().json()
        assert said["available"] is free and (free or said["reasonCode"] == "blind_sample"), said


def test_the_samples_of_a_picture_are_found_by_index(drawn):
    _, _, _, project, _, _, send = drawn
    send()
    with decision_records.connection(store.v2_dir(project)) as db:
        plan = " ".join(row[3] for row in db.execute(
            f"explain query plan select id, body from mes.decisions where {explanation_access.SAMPLES} "
            f"and {explanation_access.SAMPLE_PICTURE} in (?,?)", ("a", "b")))
    assert "decisions_blind_samples" in plan and "SCAN" not in plan, plan
