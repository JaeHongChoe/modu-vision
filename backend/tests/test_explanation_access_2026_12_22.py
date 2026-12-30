"""The rulings on the second cross-check of the evidence maps, beyond the cross-check's own reproductions."""
import hashlib
import io
import json
from pathlib import Path

from PIL import Image
import pytest

from backend.api.v2 import (
    carried, decision_records, explanation_access, explanations, image_cache, inspection, line_answers, model_binding, store,
)
from backend.engine import project_labelsets
from backend.tests.test_api_v2 import png, save_good_label, server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, inspected, saved_result
from backend.tests.test_crosscheck_explain_round2_2026_12_22 import local_cache, same_photo  # noqa: F401
from backend.tests.test_crosscheck_verdict import decide, project_of, terminal
from backend.tests.test_review_claude_explain_2026_12_22 import join
from backend.tests.test_review_pace_2026_12_20 import act, second_item
from backend.tests.test_team_server import login, team  # noqa: F401

NOTE = "map_during_second_check"


def notes(client, predict):
    base = predict.split("/models/")[0]
    return [e for e in client.get(base + "/access").json()["history"] if e["event"] == NOTE]


def test_a_fresh_submission_during_the_check_is_noted(same_photo, team):  # noqa: F811
    other, _, _, _, predict, upload, _ = same_photo
    owner = team[1]
    assert notes(owner, predict) == []
    owner.post(predict, files=upload).raise_for_status()   # the first reviewer may see the map
    other.post(predict, files={"file": ("c.png", png(), "image/png")}).raise_for_status()   # another picture
    other.post(predict.split("?")[0], files=upload).raise_for_status()   # no map was asked for
    assert notes(owner, predict) == []
    sent = other.post(predict, files=upload, data={"preview": "inline"})
    assert sent.json()["heatmapUrl"].startswith("data:image/png")
    entry, = notes(owner, predict)
    assert entry["actor"] == "member" and entry["modelId"] == JOB and entry["count"] == 1
    assert set(entry["rows"][0]) == {"run", "photoId"}


def test_no_map_when_the_note_cannot_be_written(same_photo, monkeypatch):  # noqa: F811
    other, _, _, _, predict, upload, _ = same_photo

    def full(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(explanation_access.access, "audit", full)
    answer = other.post(predict, files=upload, data={"preview": "inline"})
    answer.raise_for_status()
    assert not answer.json().get("heatmapUrl") and answer.json()["prediction"]
    assert answer.json()["explanationReason"] == explanations.REASONS["failed"]


def test_every_address_opens_again_after_the_second_opinion(same_photo, team):  # noqa: F811
    other, original, duplicate, evaluation, predict, _, prior = same_photo
    owner = team[1]
    base = predict.split("/models/")[0]
    for url in (duplicate, evaluation):   # the first reviewer keeps every address
        assert owner.get(url).json()["mapUrl"]
    assert owner.get(prior).is_success
    refused = other.get(prior)
    assert refused.status_code == 422 and refused.json()["message"] == explanations.REASONS["second_check"]
    for url in (duplicate, evaluation):
        body = other.get(url).json()
        assert body["reasonCode"] == "second_check" and body["target"] is None and body["method"] is None
    item = second_item(other, base)
    act(other, base, item, "claim").raise_for_status()
    act(other, base, item, "decide", verdict="NG", visibleMs=900, note="사진 전체 확인").raise_for_status()
    assert other.get(duplicate + ".png").content == original
    assert other.get(evaluation).json()["available"]
    shown = other.get(prior)
    assert shown.is_success and shown.headers["cache-control"] == "no-store"


def whole_answers(client, url):
    """All that this person reads of the photo and of its map: the list, the rows, the single photo, the map and its picture."""
    run = url.split("/photos/")[0]
    answers = [client.get(address) for address in (run + "/photos", run + "/rows", run + "/photos?after=0&limit=1", url, url + ".png")]
    return [(answer.status_code, answer.json()) for answer in answers]


def test_a_possible_second_person_gets_no_map_until_the_photo_is_settled(team, monkeypatch):  # noqa: F811
    """A map that is there before the hidden first pass and gone after it would say that somebody has answered (R195)."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    _, _, _, url = inspected(app.state.core, owner, monkeypatch)
    base, run = url.split("/inspections/")[0], url.split("/photos/")[0]
    other = join(app, owner, base, "inspector")
    offered = lambda client: client.get(run + "/photos").json()["items"][0].get("explanationUrl")  # noqa: E731
    assert other.get(url).json()["available"] and offered(other)   # the check is off
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    before = whole_answers(other, url)
    assert before[3][1]["reasonCode"] == "undecided" and before[3][1]["reason"] == explanations.REASONS["undecided"]
    assert before[4][0] == 422 and not offered(other), before
    assert owner.get(url).json()["available"] and offered(owner)   # an administrator is told that a pass waits
    summary = owner.get(run).json()
    decide(owner, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    assert whole_answers(other, url) == before
    decide(other, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    for reader in (owner, other):   # both have answered
        assert reader.get(url).json()["available"] and reader.get(url + ".png").is_success and offered(reader)


def test_a_map_of_the_same_picture_elsewhere_does_not_tell_of_a_first_pass(team, monkeypatch):  # noqa: F811
    """R663. In the evaluation, in another inspection whose decision is settled and in an earlier preview the map holds only what
    the model computed. Whoever may be the second person has it before the hidden first pass, and gets the same after it."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    _, _, photo, _, evaluated = saved_result(app.state.core, owner, monkeypatch, "plain")
    base = evaluated.split("/models/")[0]
    other = join(app, owner, base, "inspector")
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    model, data = f"{base}/models/{JOB}", photo.read_bytes()

    def inspected_photo(name):
        sent = owner.post(model + "/inspections/upload", files=[("files", (name, data, "image/png"))]).raise_for_status()
        run = f"{base}/inspections/{sent.json()['id']}"
        return run, terminal(owner, run)

    settled, there = inspected_photo("a.png")
    for person in (owner, other):
        decide(person, settled, there, 1, "OK", 0, visibleMs=900).raise_for_status()
    # An inspector makes no preview; the address of one opens for them.
    preview = owner.post(model + "/predict?explain=true", files=dict(file=("a.png", data, "image/png"))).raise_for_status().json()
    run, summary = inspected_photo("b.png")
    places = [evaluated, evaluated + "/map.png", f"{settled}/photos/1/explanation", f"{settled}/photos/1/explanation.png",
              preview["heatmapUrl"]]

    def seen():
        answers = [other.get(place) for place in places]
        return [(answer.status_code, {key: value for key, value in answer.json().items() if key != "milliseconds"}
                 if "json" in answer.headers["content-type"] else hashlib.sha256(answer.content).hexdigest()) for answer in answers]

    before = seen()
    assert [status for status, _ in before] == [200] * 5 and before[0][1]["available"] and before[2][1]["available"], before
    here = whole_answers(other, f"{run}/photos/1/explanation")
    assert here[3][1]["reasonCode"] == "undecided"
    decide(owner, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    assert seen() == before and whole_answers(other, f"{run}/photos/1/explanation") == here
    assert "admin" not in str(before)


def test_the_painted_photo_does_not_tell_of_a_first_pass(team, monkeypatch):  # noqa: F811
    """The marks of the model on the photo and on its tiles are the same before the hidden first pass and after it."""
    from backend.tests.test_crosscheck_verdict import goodbad, stand_in, upload

    app, owner = team
    owner.headers.update(login(owner, "admin"))
    box = dict(x=4, y=4, w=20, h=14, cls="NG", confidence=.6)
    stand_in(monkeypatch, lambda name: dict(prediction="OK", confidence=.6, verdict="REVIEW", boxes=[box], regions=[dict(box)]))
    _, base, _ = goodbad(app.state.core, owner, "그린 사진")
    other = join(app, owner, base, "inspector")
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(owner, base, ["a.png"])
    summary = terminal(owner, run)

    def painted():
        answers = [other.get(f"{run}/photos/1/{path}", params=params) for path in ("image", "view/base.jpg", "view/0/0/0.jpg")
                   for params in (dict(overlay=True), dict(overlay=True, paint=False), {})]
        return [(answer.status_code, answer.headers["content-type"], hashlib.sha256(answer.content).hexdigest()) for answer in answers]

    before = painted()
    assert {status for status, *_ in before} == {200}, before
    assert before[0] != before[2]   # something is painted
    decide(owner, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    assert painted() == before


def test_the_first_person_judges_without_the_map_too(team, monkeypatch):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    _, _, _, url = inspected(app.state.core, owner, monkeypatch)
    base, run = url.split("/inspections/")[0], url.split("/photos/")[0]
    first = join(app, owner, base, "inspector")
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(first, run, owner.get(run).json(), 1, "OK", 0, visibleMs=700).raise_for_status()
    assert first.get(url).json()["reasonCode"] == "undecided"   # their own pass waits: the photo is not settled
    decide(first, run, owner.get(run).json(), 1, "NG", 1, override=True).raise_for_status()
    assert first.get(url).json()["available"]   # a reject counts at once and hides nothing


def test_where_first_opinions_are_shown_the_map_goes_as_before(team, monkeypatch):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    _, _, _, url = inspected(app.state.core, owner, monkeypatch)
    base, run = url.split("/inspections/")[0], url.split("/photos/")[0]
    other = join(app, owner, base, "inspector")
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    assert other.get(url).json()["available"]
    decide(owner, run, owner.get(run).json(), 1, "OK", 0, visibleMs=700).raise_for_status()
    assert other.get(url).json()["reasonCode"] == "second_check" and owner.get(url).json()["available"]


def test_the_photo_of_a_preview_stays_visible(same_photo):  # noqa: F811
    other, _, _, _, predict, upload, _ = same_photo
    answer = other.post(predict, files=upload).json()
    assert other.get(answer["originalUrl"]).is_success
    assert other.get(answer["heatmapUrl"]).status_code == 422


def test_a_preview_of_an_earlier_version_is_refused_while_the_check_is_in_use(same_photo, team):  # noqa: F811
    app, owner = team
    other, _, _, _, predict, _, _ = same_photo
    base, model = predict.split("?")[0].removesuffix("/predict").split("/models/")
    project = project_of(app.state.core, base.rsplit("/", 1)[1])
    key = image_cache.save_mask(store.v2_dir(project), "classification-display-" + model, Image.new("RGB", (8, 8)))
    url = f"{base}/models/{model}/explanations/uploads/{key}"
    assert other.get(url).status_code == 422
    owner.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    assert other.get(url).is_success


def line_record(project, state, *, digest, first="admin", data=None):
    pixels = inspection.carry.pixel_identity(data) if data else None   # taken when the photo arrives
    body = json.dumps(dict(source="api", photoHash=digest, photoPixels=pixels, lineSecondCheck=dict(state=state, first=first)))
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
        if data:
            # Nothing reads the kept file again to answer a request: it would not decode.
            db.execute("insert or replace into mes.field_images values(?,?)", (digest, b"kept elsewhere"))
        db.execute("insert or replace into mes.decisions values(?,?,?)",
                   ("line-1", "2026-12-22T00:00:00+00:00", body))


@pytest.mark.parametrize("stored", ["same_file", "other_file"])
def test_a_waiting_line_record_hides_the_same_picture(team, monkeypatch, stored):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    other = join(app, owner, url.split("/inspections/")[0], "inspector")
    data = (root / "1").read_bytes()
    if stored == "other_file":   # the same picture saved again in another format
        out = io.BytesIO()
        Image.open(io.BytesIO(data)).convert("RGB").save(out, "BMP")
        assert out.getvalue() != data
        data = out.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    assert other.get(url).json()["available"]
    line_record(project, "pending", digest=digest, data=data)
    assert other.get(url).json()["reasonCode"] == "second_check" and other.get(url + ".png").status_code == 422
    assert owner.get(url).json()["available"]
    line_record(project, "pending", digest="0" * 64)
    assert other.get(url).json()["available"]
    line_record(project, "agreed", digest=digest, data=data)
    assert other.get(url).json()["available"]


def test_a_waiting_line_record_that_was_answered_before_the_judgement_is_known_by_its_picture(team, monkeypatch):  # noqa: F811
    """A timeout is stored without its picture, and what the model said late does not add it. The first person's word on the
    record puts the picture into the ledger's index."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    other = join(app, owner, url.split("/inspections/")[0], "inspector")
    line_record(project, "pending", digest="0" * 64)   # another file, and the record names no picture
    assert other.get(url).json()["available"]
    with decision_records.connection(store.v2_dir(project)) as db:
        carried.line_pixels(db, dict(decisionId="line-1", verdict="재검"),
                            inspection.carry.pixel_identity((root / "1").read_bytes()))
    assert other.get(url).json()["reasonCode"] == "second_check"
    assert owner.get(url).json()["available"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("stored", ["same_file", "other_file"])
def test_a_reject_of_a_process_that_ended_before_the_comparison_is_known_by_its_picture(team, monkeypatch, stored):  # noqa: F811
    """R290. The reject is kept the moment the model says it. The process ends before the picture is compared, and the
    record is made of what was kept: a first person passes it, and the second check is pending."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    base = url.split("/inspections/")[0]
    other = join(app, owner, base, "inspector")
    # First opinions are shown: where they are not, no map of the undecided photo is offered before the pass either.
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    data = (root / "1").read_bytes()
    if stored == "other_file":
        out = io.BytesIO()
        Image.open(io.BytesIO(data)).convert("RGB").save(out, "BMP")
        data = out.getvalue()
    known = dict(decisionId="line-1", project="p", time="2026-12-25T00:00:00+00:00", source="api", modelId=JOB,
                 photoHash=hashlib.sha256(data).hexdigest(), name="part.png", verdict="재검", reasons=["timeout"],
                 overrideHistory=[], policy={}, regions=[], approximatePart=True)
    said = dict(modelVerdict="NG", modelWouldPass=False, verdict="불합격", reasons=["NG"], prediction="NG", score=.9, regions=[],
                policy={}, modelVersion="1", policyVersion="1", modelFingerprint="f" * 64)
    line_answers.keep_reject(project, known, said, key="part", fingerprint="[]", line_key="k", data=data)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert not db.execute("select 1 from mes.line_words").fetchone()   # the comparison never came
    monkeypatch.setattr(line_answers, "_INSTANCE", "after-restart")
    assert line_answers.recover(project) == 1
    assert other.get(url).json()["available"]   # nobody passed it yet
    owner.put(base + "/line-decisions/line-1/confirmation", json=dict(
        revision=0, verdict="OK", visibleMs=900, partChecked=True, note="부품을 직접 확인함")).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id='line-1'").fetchone()[0])
    assert body["lineSecondCheck"]["state"] == "pending"
    assert other.get(url).json()["reasonCode"] == "second_check" and other.get(url + ".png").status_code == 422
    assert owner.get(url).json()["available"]


def test_a_damaged_text_of_a_waiting_line_record_stops_no_other_map(team, monkeypatch):  # noqa: F811
    """One byte that is no UTF-8 made SQLite's whole answer unreadable. Until the ledger is compared the record still waits for
    what is left of it. Then a re-check stands in its place that the next person decides from the beginning (R467)."""
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    other = join(app, owner, url.split("/inspections/")[0], "inspector")
    unrelated = url.replace("/photos/1/", "/photos/2/")
    line_record(project, "pending", digest="damaged", data=(root / "1").read_bytes())
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=cast(replace(cast(body as blob),cast('damaged' as blob),x'ff') as text)"
                   " where id='line-1'")
    assert other.get(url).raise_for_status().json()["reasonCode"] == "second_check"   # known by its picture
    said = other.get(unrelated).raise_for_status().json()
    assert said["available"], said
    with decision_records.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id='line-1'").fetchone()[0])
    assert (body["verdict"], body["reasons"], body["humanVerdict"]) == ("재검", ["record_damaged"], None)
    assert "lineSecondCheck" not in body and other.get(url).raise_for_status().json()["available"]


def test_the_waiting_records_are_found_by_index(server, monkeypatch):  # noqa: F811
    project, *_ = inspected(*server, monkeypatch)
    with decision_records.connection(store.v2_dir(project)) as db:
        line = " ".join(r[3] for r in db.execute(
            f"explain query plan select id from mes.decisions where {explanation_access.PENDING_LINE}"))
        photo = " ".join(r[3] for r in db.execute(
            "explain query plan SELECT run, pid FROM mes.photo_decisions WHERE pixels=?", ("x",)))
    assert "decisions_line_waiting" in line
    assert "photo_decisions_pixels" in photo and "SCAN" not in photo


def test_a_role_taken_away_while_drawing_counts(team, monkeypatch):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, _, url = inspected(app.state.core, owner, monkeypatch)
    other = join(app, owner, url.split("/inspections/")[0], "inspector")
    overlay = explanations.overlay

    def while_drawing(*args):
        with store.transaction(project) as state:
            state.update(accessMode="assigned", projectRoles={})
        return overlay(*args)

    monkeypatch.setattr(explanations, "overlay", while_drawing)
    assert other.get(url + ".png").status_code in (403, 404)


def details(root, change):
    with inspection.connection(root) as db:
        found = inspection.carry.read(db, 1)
        change(found)
        db.execute("update evidence set details=? where pid=1", (json.dumps(found),))


def test_a_model_of_a_family_without_a_map_is_not_called_missing(server, monkeypatch):  # noqa: F811
    """Seen on the page: the model that had just judged the photo "could not be found"."""
    project, model, root, url = inspected(*server, monkeypatch)
    folder = Path(project["models_dir"]) / JOB
    (folder / "classifier.onnx").rename(folder / "best_model.pt")
    assert server[1].get(url).json()["reasonCode"] == "model_missing"   # other files than those that judged it
    details(root, lambda found: found.update(mapModel=model_binding.fingerprint(project, JOB)))
    said = server[1].get(url).raise_for_status().json()
    assert (said["available"], said["reasonCode"]) == (False, "unsupported_model"), said


def test_each_mismatch_says_why(server, monkeypatch):  # noqa: F811
    project, model, root, url = inspected(*server, monkeypatch)
    api = server[1]
    assert api.get(url).json()["available"]
    saved = (root / "1").read_bytes()
    Image.new("RGB", (80, 40), "white").save(root / "1", format="PNG")
    body = api.get(url).json()
    assert (body["reasonCode"], body["reason"], body["target"]) == (
        "photo_changed", explanations.REASONS["photo_changed"], None)
    (root / "1").write_bytes(saved)
    assert api.get(url).json()["available"]
    meta = model.root / "model_meta.json"
    kept = meta.read_bytes()
    meta.write_text(json.dumps(dict(json.loads(kept), classes=["OK", "NG"])))   # the same graph, other names
    assert api.get(url).json()["reasonCode"] == "model_files_changed"
    meta.write_bytes(kept)
    assert api.get(url).json()["available"]
    details(root, lambda d: d.pop("mapModel"))   # inspected before the model file was recorded
    body = api.get(url).json()
    assert (body["reasonCode"], body["reason"]) == ("unrecorded", explanations.REASONS["unrecorded"])
    assert api.get(url + ".png").status_code == 422


def test_an_upgrade_of_the_product_keeps_the_maps(server, monkeypatch):  # noqa: F811
    _, _, _, url = inspected(*server, monkeypatch)
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda root, *files: "another version")
    assert server[1].get(url).json()["available"]


def test_a_decision_and_its_undo_keep_the_record(server, monkeypatch):  # noqa: F811
    _, _, root, url = inspected(*server, monkeypatch)
    api, run = server[1], url.split("/photos/")[0]
    summary = api.get(run).json()
    decide(api, run, summary, 1, "NG", 0, visibleMs=900).raise_for_status()
    assert api.get(url).json()["available"]
    api.delete(run + "/photos/1/decision",
               params=dict(revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    assert api.get(url).json()["available"]
    with inspection.connection(root) as db:
        assert inspection.carry.read(db, 1)["mapModel"]


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.suffix in (".json",)}


def test_reads_say_what_is_missing_and_write_nothing(server, monkeypatch):  # noqa: F811
    project, _, _, url = inspected(*server, monkeypatch)
    api, base, root = server[1], url.split("/inspections/")[0], Path(project["project_dir"])
    selected = project_labelsets.create_labelset(root, "검토용")["id"]
    project_labelsets.activate_labelset(root, selected)
    api.get(base).raise_for_status()   # a read answers for the new selection without storing it
    assert selected not in (root / "project.json").read_text()
    save_good_label(api, base, "OK").raise_for_status()
    assert selected in (root / "project.json").read_text()
    kept = (root / "labelsets.json").read_bytes()
    (root / "labelsets.json").unlink()
    before = files(root)
    for path in (base, url, base + "/photos", url.split("/photos/")[0]):
        answer = api.get(path)
        assert answer.status_code == 409 and answer.json()["code"] == "project_incomplete"
        assert "labelsets.json" in answer.json()["message"]
    listed = api.get("/api/v2/projects").json()
    assert project["id"] in json.dumps(listed)
    assert files(root) == before
    (root / "labelsets.json").write_bytes(kept)
    assert api.get(url).json()["available"]


def test_a_missing_registry_of_the_default_set_is_not_written_by_a_read(server, monkeypatch):  # noqa: F811
    project, _, _, url = inspected(*server, monkeypatch)
    registry = Path(project["project_dir"]) / "labelsets.json"
    registry.unlink(missing_ok=True)
    assert server[1].get(url).json()["available"] and not registry.exists()


def test_outsiders_do_not_learn_that_a_project_is_incomplete(team, monkeypatch):  # noqa: F811
    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, _, url = inspected(app.state.core, owner, monkeypatch)
    base = url.split("/inspections/")[0]
    other = join(app, owner, base, "inspector")
    root = Path(project["project_dir"])
    project_labelsets.activate_labelset(root, project_labelsets.create_labelset(root, "검토용")["id"])
    save_good_label(owner, base, "OK").raise_for_status()
    (root / "labelsets.json").unlink()
    assert other.get(base).json()["code"] == owner.get(base).json()["code"] == "project_incomplete"
    with store.transaction(project) as state:
        state.update(accessMode="assigned", projectRoles={})
    assert other.get(base).status_code == 404 and other.get(base).json()["code"] == "not_found"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("first", ["timeout", "reject"])
def test_late_reject_without_kept_photo_hides_other_file_of_picture(team, monkeypatch, first):  # noqa: F811
    """The answer was a timeout. Its record and the model's reject are written in either order, and the photo is lost
    before the first opinion."""
    from backend.api.v2 import line_inference
    from backend.tests.line_photos import lose

    app, owner = team
    owner.headers.update(login(owner, "admin"))
    project, _, root, url = inspected(app.state.core, owner, monkeypatch)
    base = url.split("/inspections/")[0]
    other = join(app, owner, base, "inspector")
    # First opinions are shown: where they are not, no map of the undecided photo is offered before the pass either.
    owner.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    original = (root / "1").read_bytes()
    out = io.BytesIO()
    Image.open(io.BytesIO(original)).convert("RGB").save(out, "BMP")
    data = out.getvalue()
    assert data != original and line_answers.picture(data) == line_answers.picture(original)
    timed_out = dict(decisionId="line-1", project=project["id"], time="2026-12-25T00:00:00+00:00", source="api",
                     modelId=JOB, photoHash=hashlib.sha256(data).hexdigest(), name="part.bmp", verdict="재검",
                     reasons=["timeout"], overrideHistory=[], policy={}, regions=[], approximatePart=True)
    late = dict(modelVerdict="NG", modelWouldPass=False, verdict="불합격", reasons=["NG"], prediction="NG", score=.9,
                regions=[], policy={}, modelVersion="1", policyVersion="1", modelFingerprint="f" * 64)
    if first == "timeout":
        with decision_records.connection(store.v2_dir(project)) as db:
            decision_records.save(db, timed_out)
        line_answers.keep_reject(project, timed_out, late, data=data)
    else:
        line_answers.keep_reject(project, timed_out, late, key="part", fingerprint="[]", line_key="k", data=data)
        line_inference.record_line(project, dict(timed_out), data=data, region_revision=0, wait_limit=None, deadline=0.,
                                   answering=True)
    with decision_records.connection(store.v2_dir(project)) as db:
        kept = json.loads(db.execute("select body from mes.decisions where id='line-1'").fetchone()[0])
    assert kept["lateFinding"] and kept["photoPixels"] == line_answers.picture(data)
    lose(project, timed_out["photoHash"])
    assert other.get(url + ".png").status_code == 200
    owner.put(base + "/line-decisions/line-1/confirmation", json=dict(
        revision=0, verdict="OK", visibleMs=900, partChecked=True, note="부품을 직접 확인함")).raise_for_status()
    assert other.get(url + ".png").status_code == 422
    assert other.get(url).json()["reasonCode"] == "second_check"


def test_published_inspection_uses_its_saved_grid_only_on_its_own_photo(server, monkeypatch):  # noqa: F811
    _, _, root, url = inspected(*server, monkeypatch)
    api = server[1]
    details(root, lambda d: d.pop("mapModel"))
    with inspection.connection(root) as db:
        db.execute("""update photos set result=json_set(result,'$.classificationCAM',json('[[0,255],[0,0]]'))
                      where id=1""")
    monkeypatch.setattr(explanations, "_load", lambda *_: pytest.fail("must not recompute"))
    response = api.get(url).raise_for_status().json()
    assert response["available"] and response["target"] == "NG"
    with Image.open(io.BytesIO(api.get(response["mapUrl"]).raise_for_status().content)) as layer:
        assert layer.mode == "RGBA" and layer.getbbox()
    Image.new("RGB", (80, 40), "white").save(root / "1", format="PNG")
    assert api.get(url).json()["reasonCode"] == "photo_changed"
    assert api.get(url + ".png").status_code == 422
