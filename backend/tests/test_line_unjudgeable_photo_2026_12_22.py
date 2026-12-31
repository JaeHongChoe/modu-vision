"""A line request with a valid line key and a part number or a request key always leaves a record. A photo the server cannot judge is a
recorded re-check with a fixed reason, never a refusal without a record and never a pass; its resend gets the same
record. A request that names neither stays the plain refusal it was (the installation check of a line computer sends
an empty one on purpose)."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image
import pytest

from backend.api.v2 import decision_records, line_inference, line_keys, routes, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_prerequisites_2026_12_22 import check, line_key, must, own_pass, recorded  # noqa: F401
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("opened_release")


def picture(fmt, *, deep=False, frames=1, info=None):
    out = io.BytesIO()
    image = Image.fromarray(np.full((8, 8), 40000, np.uint16)) if deep else Image.new("RGB", (8, 8), "gray")
    options = dict(save_all=True, append_images=[Image.new("RGB", (8, 8), "red")] * (frames - 1)) if frames > 1 else {}
    if info:
        from PIL.PngImagePlugin import PngInfo
        options["pnginfo"] = PngInfo()
        options["pnginfo"].add_text(info, "1")
    image.save(out, fmt, **options)
    return out.getvalue()


def form(data):
    return dict(files={"file": ("part.png", data, "image/png")})


LIMIT = 4096
UNJUDGEABLE = {
    "16-bit": (lambda: form(picture("PNG", deep=True)), "unsupported_depth"),
    "several photos": (lambda: form(picture("TIFF", frames=2)), "multiple_frames"),
    "format": (lambda: form(picture("GIF")), "unsupported_format"),
    "enhanced copy": (lambda: form(picture("PNG", info="modu.enhanced")), "derived_image"),
    "synthetic": (lambda: form(picture("PNG", info="modu.synthetic")), "synthetic"),
    "undecodable": (lambda: form(b"this is no photo"), "unreadable"),
    "empty file": (lambda: form(b""), "no_photo"),
    "oversized": (lambda: form(png(dot=0) + b"\0" * LIMIT), "too_large"),
    "no photo field": (lambda: dict(files={"other": ("part.png", png(dot=0), "image/png")}), "no_photo"),
    "empty body": (lambda: dict(content=b""), "no_photo"),
    "wrong content type": (lambda: dict(content=png(dot=0), headers={"Content-Type": "image/png"}), "no_photo"),
    "form without boundary": (lambda: dict(content=b"x", headers={"Content-Type": "multipart/form-data"}), "no_photo"),
    "body over the server limit": (lambda: dict(content=b"x", headers={
        "Content-Type": "multipart/form-data; boundary=a", "Content-Length": str(300 * 1024**2)}), "too_large"),
    "body cut off": (lambda: dict(content=b"x", headers={
        "Content-Type": "multipart/form-data; boundary=a", "Content-Length": "500"}), "photo_incomplete"),
}


def count(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return db.execute("select count(*) from mes.decisions").fetchone()[0]


def post(api, base, key, made, *, request=None, **params):
    headers = {"Authorization": "Bearer " + key["key"], **made.pop("headers", {})}
    if request:
        headers["Idempotency-Key"] = request
    return api.post(base + "/models/operating/infer", params=params, headers=headers, **made)


@pytest.mark.parametrize("request_key", [None, "kept"], ids=["no request key", "request key"])
@pytest.mark.parametrize("kind", UNJUDGEABLE)
def test_a_photo_that_cannot_be_judged_is_a_recorded_recheck(own_pass, reviewers, monkeypatch, kind, request_key):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    make, reason = UNJUDGEABLE[kind]
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", LIMIT)
    key = line_key(api, base, "라인")
    before = count(project)
    answer = post(api, base, key, make(), request=request_key, partId="part-1")
    check(answer.status_code == 200, (answer.status_code, answer.text[:200]))
    body = answer.json()
    check((body["verdict"], body["reasons"], body["partId"]) == ("재검", [reason], "part-1"), body)
    check(count(project) == before + 1, "no record")
    record = recorded(project, body)
    check((record["verdict"], record["reasons"], record["partId"], record["lineKey"]["id"])
          == ("재검", [reason], "part-1", key["id"]), record)
    said = body["reasonDetails"][0]["message"]
    check(said and "이유 코드" not in said, said)  # a sentence of its own, not the one for an unknown code
    page = api.get(base + "/decisions", params=dict(newestFirst=True)).json()["items"]
    shown = [row for row in page if row["decisionId"] == body["decisionId"]]
    check(shown and shown[0]["reasons"] == [reason], shown)
    if request_key:
        again = post(api, base, key, make(), request=request_key, partId="part-1")
        check(again.status_code == 200 and again.json()["decisionId"] == body["decisionId"]
              and (again.json()["verdict"], again.json()["reasons"]) == ("재검", [reason]), again.text[:300])
        check(count(project) == before + 1, "the resend left another record")


def test_a_photo_that_breaks_while_it_is_decoded_is_unreadable_and_no_fault_of_the_model(own_pass, reviewers, monkeypatch):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key, whole = line_key(api, base, "라인"), png(dot=0)

    def decoder(*_):
        raise RuntimeError("broken data stream")

    monkeypatch.setattr(line_inference, "evaluate", decoder)
    cut = post(api, base, key, form(whole[:len(whole) // 2]), request="cut", partId="p").raise_for_status().json()
    check((cut["verdict"], cut["reasons"]) == ("재검", ["unreadable"]), cut["reasons"])

    def error():
        with line_keys.connect(api.app.state.core.state.project_dir) as db:
            row = db.execute("select message from key_errors where id=?", (key["id"],)).fetchone()
        return row and row[0]

    check(error() is None, "a broken photo stopped the line")
    # The control: the same failure on a whole photo is the model's.
    model = post(api, base, key, form(whole), request="whole", partId="p").raise_for_status().json()
    must(model["reasons"] == ["processing_failed"] and error(), (model["reasons"], error()))


def test_the_whole_photo_sent_again_after_a_cut_off_one_gets_the_same_recheck(own_pass, reviewers):  # noqa: F811
    """What a line computer really does after a lost connection: the same request key, now with all of the photo
    (which passes when it is new: the control in ``own_pass``)."""
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key = line_key(api, base, "라인")
    cut = post(api, base, key, UNJUDGEABLE["body cut off"][0](), request="cut", partId="part-1").raise_for_status().json()
    must(cut["reasons"] == ["photo_incomplete"], cut)
    before = count(project)
    again = post(api, base, key, form(png(dot=0)), request="cut", partId="part-1")
    check(again.status_code == 200 and (again.json()["decisionId"], again.json()["verdict"], again.json()["reasons"])
          == (cut["decisionId"], "재검", ["photo_incomplete"]), again.text[:300])
    check(count(project) == before, "the resend left another record")
    # Another part under this request key is another request.
    other = post(api, base, key, form(png(dot=0)), request="cut", partId="part-2")
    check(other.status_code == 409 and other.json()["code"] == "idempotency_conflict", other.text[:300])


def test_a_request_key_that_cannot_be_kept_still_leaves_a_record(own_pass, reviewers):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    key = line_key(api, base, "라인")
    answer = post(api, base, key, form(png(dot=0)), request="not a key!", partId="part-1")
    check(answer.status_code == 200 and answer.json()["reasons"] == ["invalid_request_key"], answer.text[:200])
    check(recorded(project, answer.json())["verdict"] == "재검", "no record")


@pytest.mark.parametrize("kind,status", [("16-bit", 422), ("empty body", 422), ("oversized", 413)])
def test_a_request_that_names_no_part_and_no_request_key_stays_a_plain_refusal(own_pass, reviewers, monkeypatch, kind, status):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", LIMIT)
    key, before = line_key(api, base, "라인"), count(project)
    answer = post(api, base, key, UNJUDGEABLE[kind][0]())
    must((answer.status_code, count(project)) == (status, before), answer.text[:200])


@pytest.mark.parametrize("kind", ["16-bit", "undecodable", "empty body", "oversized"])
def test_a_request_key_alone_is_enough_for_a_record(own_pass, reviewers, monkeypatch, kind):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", LIMIT)
    make, reason = UNJUDGEABLE[kind]
    key, before = line_key(api, base, "라인"), count(project)
    answer = post(api, base, key, make(), request="alone")
    check(answer.status_code == 200 and answer.json()["reasons"] == [reason], answer.text[:200])
    again = post(api, base, key, make(), request="alone")
    check(again.status_code == 200 and again.json()["decisionId"] == answer.json()["decisionId"], again.text[:200])
    check(count(project) == before + 1, "not exactly one record")


def test_a_request_without_a_valid_line_key_leaves_nothing(own_pass, reviewers):  # noqa: F811
    api, _, base, _ = reviewers
    _, _, _, project, _ = own_pass
    before = count(project)
    answer = post(api, base, {"key": "wrong"}, UNJUDGEABLE["16-bit"][0](), partId="part-1")
    must((answer.status_code, count(project)) == (401, before), answer.text[:200])


def test_keyed_depth_http(team):  # noqa: F811
    """From the second cross-check of the region position (major 7): HTTP and the ledger agree about a refused line photo,
    without a part number and without an operating model."""
    _, client = team
    headers = login(client, "admin")
    pid = client.post("/api/v2/projects", json={"name": "원본 깊이", "task": "classification"}, headers=headers).json()["id"]
    base = f"/api/v2/projects/{pid}"
    issued = client.post(base + "/inference-keys", json={"name": "검사"}, headers=headers).json()
    client.cookies.clear()
    response = client.post(base + "/models/missing/infer", files={"file": ("piece.png", picture("PNG", deep=True))},
                           headers={"Authorization": "Bearer " + issued["key"], "Idempotency-Key": "depth"})
    login(client, "admin")
    visible = client.get(base + "/decisions").json()["items"]
    check(response.status_code == 200, response.text[:200])
    check(response.json()["verdict"] == "재검" and response.json()["reasons"] == ["unsupported_depth"]
          and len(visible) == 1, len(visible))
