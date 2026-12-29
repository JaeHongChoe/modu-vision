"""Acceptance review: hostile input through the team listener's import, line and report paths.

Each test sends what a careless or hostile client could send and checks what is stored, what is answered and that
the listener keeps serving:

* malformed files of every accepted format (truncated, header only, empty) are skipped as unreadable;
* photos that declare huge dimensions are refused before their pixels are decoded;
* the content decides the format, and only the accepted formats are decoded: an EPS, GIF or icon named .png is
  refused without its decoder running (the EPS decoder starts Ghostscript), on import and on a line request;
* one request with 100,000 tiny files is refused at once and nothing is stored;
* control characters and path syntax in names are refused; reserved device names and invisible characters are kept
  as data;
* markup and formula text in photo names is data in the JSON routes and text in the HTML, CSV and XLSX reports;
* oversized and deeply nested archives are refused by the archive reader before anything is written.
"""
import io
import json
import resource
import struct
import time
import zipfile
import zlib

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.tests import fault_harness as h

FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF",
           ".webp": "WEBP"}
EPS = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 16 16\n%%EndComments\nshowpage\n%%EOF\n"
MARKUP = ['<img src=x onerror=alert(1)>.png', '"><svg onload=alert(2)>.png', '=HYPERLINK("a.test")+1.png',
          '@SUM(1+1)*cmd.png']


def encode(fmt, size=(24, 24), color=(120, 80, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, fmt)
    return buffer.getvalue()


def png_declaring(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = zlib.compress(b"\0" * (width * 3 + 1) * 2)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", rows) + chunk(b"IEND", b""))


def bmp_declaring(width, height):
    info = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, 16, 2835, 2835, 0, 0)
    return struct.pack("<2sIHHI", b"BM", 54 + 16, 0, 0, 54) + info + b"\0" * 16


def jpeg_declaring(width, height):
    data = bytearray(encode("JPEG"))
    at = data.index(b"\xff\xc0")
    data[at + 5:at + 9] = struct.pack(">HH", height, width)
    return bytes(data)


@pytest.fixture(scope="module")
def team(tmp_path_factory):
    from backend.team_server import make_app

    root = tmp_path_factory.mktemp("input")
    (root / "dist" / "assets").mkdir(parents=True)
    (root / "dist" / "index.html").write_text("frontend", encoding="utf-8")
    app = make_app(root / "data", root / "dist", h.ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    app.state.accounts.bootstrap("admin", h.PASSWORD)
    client = TestClient(app, base_url=h.ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                        json={"username": "admin", "password": h.PASSWORD})
    assert login.status_code == 200, login.text
    return client, {"Origin": h.ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}, root


@pytest.fixture(scope="module")
def designated(team):
    """A project with a designated model (the smoke recipe on the CPU)."""
    client, headers, root = team
    project = h.create_project(client, headers, "입력 시험 운영")
    h.import_photos(client, headers, project, {"OK": 6, "NG": 6})
    base = f"/api/v2/projects/{project}"
    started = client.post(f"{base}/training", headers=headers, json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    assert h.wait_job(client, headers, project, model)["state"] == "done"
    assert client.put(f"{base}/models/{model}/active", headers=headers, json={"reason": "입력 시험"}).status_code == 200
    return project, model


@pytest.fixture
def trained(team, designated, opened_release):
    """The same with a key of a line."""
    client, headers, _ = team
    key = client.post(f"/api/v2/projects/{designated[0]}/inference-keys", headers=headers, json={"name": "라인 1"}).json()["key"]
    return *designated, key


def upload(client, headers, project, named, label="OK"):
    """Import ``[(name, bytes)]`` under one label; returns (HTTP response, finished job view or None)."""
    files = [("files", (f"f{index}.bin", data, "application/octet-stream")) for index, (_, data) in enumerate(named)]
    paths = [f"{label}/{name}" for name, _ in named]
    response = client.post(f"/api/v2/projects/{project}/imports", headers=headers, files=files,
                           data={"relativePaths": paths})
    if response.status_code != 202:
        return response, None
    return response, h.wait_job(client, headers, project, response.json()["id"])


def skipped(view):
    return {item["name"]: item["reason"] for item in view["import"]["skipped"]}


def test_malformed_files_of_every_accepted_format_are_skipped_and_the_listener_keeps_serving(team):
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS

    assert set(FORMATS) == SUPPORTED_IMAGE_EXTENSIONS
    client, headers, _ = team
    project = h.create_project(client, headers, "손상 파일")
    named, bad = [], []
    for suffix, fmt in FORMATS.items():
        good = encode(fmt)
        named.append((f"good{suffix}", good))
        for kind, data in (("truncated", good[:len(good) // 2]), ("header", good[:16] + b"\0" * 64),
                           ("empty", b"")):
            named.append((f"{kind}{suffix}", data))
            bad.append(f"{kind}{suffix}")
    _, view = upload(client, headers, project, named)
    assert view["state"] == "done", view
    assert view["import"]["added"] == len(FORMATS), view["import"]
    assert skipped(view) == {name: "unreadable" for name in bad}, skipped(view)
    rows = h.photo_rows(client, headers, project)
    assert sorted(row["name"] for row in rows.values()) == sorted(f"good{suffix}" for suffix in FORMATS)
    for pid in rows:
        assert client.get(f"/api/v2/projects/{project}/photos/{pid}/original", headers=headers).status_code == 200


def test_a_photo_declaring_huge_dimensions_is_refused_before_its_pixels_are_decoded(team):
    client, headers, _ = team
    project = h.create_project(client, headers, "큰 치수")
    huge = [("wide.png", png_declaring(20000, 20000)), ("tall.bmp", bmp_declaring(30000, 30000)),
            ("huge.jpg", jpeg_declaring(60000, 60000))]
    named = huge + [("ordinary.png", encode("PNG"))]
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    started = time.monotonic()
    response, view = upload(client, headers, project, named)
    elapsed = time.monotonic() - started
    assert view is not None, response.text
    grown_mib = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024
    assert view["state"] == "done" and view["import"]["added"] == 1, view
    assert skipped(view) == {name: "unreadable" for name, _ in huge}, skipped(view)
    # Decoding any one of them would need at least 1.2 GB; the refusal reads only the headers.
    assert grown_mib < 300 and elapsed < 30, (grown_mib, elapsed)


def test_the_content_decides_the_format_and_only_accepted_formats_are_decoded(team, monkeypatch):
    from PIL import EpsImagePlugin

    started = []

    def ghostscript(*args, **kwargs):
        started.append(args)
        raise OSError("Ghostscript is not run by this test")

    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", ghostscript)
    monkeypatch.setattr(EpsImagePlugin, "has_ghostscript", lambda: True)
    client, headers, _ = team
    project = h.create_project(client, headers, "형식 불일치")
    named = [("jpeg-inside.png", encode("JPEG")), ("page.png", EPS), ("anim.png", encode("GIF")),
             ("icon.jpg", encode("ICO", size=(16, 16))), ("note.png", b"<html><body>not a photo</body></html>"),
             ("real.txt", encode("PNG"))]
    _, view = upload(client, headers, project, named)
    assert view["state"] == "done", view
    assert view["import"]["added"] == 1, view["import"]
    assert skipped(view) == {"page.png": "unsupported_format", "anim.png": "unsupported_format",
                             "icon.jpg": "unsupported_format", "note.png": "unreadable", "real.txt": "not_image"}
    assert not started, "the EPS decoder ran"
    (row,) = h.photo_rows(client, headers, project).values()
    original = client.get(f"/api/v2/projects/{project}/photos/{row['id']}/original", headers=headers)
    assert original.status_code == 200 and original.content.startswith(b"\x89PNG")


def test_a_line_request_with_a_disguised_format_is_held_without_decoding_it(team, trained, monkeypatch):
    from PIL import EpsImagePlugin

    started = []
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *a, **k: started.append(a) or (_ for _ in ()).throw(
        OSError("Ghostscript is not run by this test")))
    monkeypatch.setattr(EpsImagePlugin, "has_ghostscript", lambda: True)
    client, headers, _ = team
    project, _, key = trained
    base = f"/api/v2/projects/{project}"
    for name, data in (("page.png", EPS), ("anim.png", encode("GIF"))):
        sent, file = {"Authorization": f"Bearer {key}"}, {"file": (name, data, "image/png")}
        # Nobody could find the part of a request that names neither a part nor a request key: it is only refused.
        refused = client.post(f"{base}/models/operating/infer", headers=sent, files=file)
        assert (refused.status_code, refused.json()["code"]) == (422, "unsupported_format"), refused.text
        answer = client.post(f"{base}/models/operating/infer", headers={**sent, "Idempotency-Key": name}, files=file)
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["verdict"] == "재검" and body["reasons"] == ["unsupported_format"], body
    assert not started, "the EPS decoder ran"


def test_a_line_request_never_passes_a_clipped_or_incomplete_photo(team, trained):
    from backend.tests.test_photo_input_safety import photo

    client, _, _ = team
    project, _, key = trained
    for depth, code in [(True, "unsupported_depth"), (False, "multiple_frames")]:
        uploaded = {"file": ("part.tif", photo("TIFF", depth), "image/tiff")}
        path = f"/api/v2/projects/{project}/models/operating/infer"
        headers = {"Authorization": f"Bearer {key}"}
        response = client.post(path, headers=headers, files=uploaded)
        assert (response.status_code, response.json()["code"]) == (422, code), response.text  # nobody could find it again
        # With a request key it leaves a record that a resend finds again: the same re-check, never a pass.
        kept = [client.post(path, headers={**headers, "Idempotency-Key": f"image-guard-{code}"}, files=uploaded)
                for _ in range(2)]
        assert [answer.status_code for answer in kept] == [200, 200], [answer.text for answer in kept]
        assert [(answer.json()["verdict"], answer.json()["reasons"]) for answer in kept] == [("재검", [code])] * 2
        assert kept[0].json()["decisionId"] == kept[1].json()["decisionId"]


def test_one_request_with_a_hundred_thousand_tiny_files_is_refused_at_once(team):
    client, headers, _ = team
    project = h.create_project(client, headers, "작은 파일 십만 개")
    tiny = encode("PNG", size=(1, 1))
    files = [("files", (f"t{index}.png", tiny, "image/png")) for index in range(100_000)]
    started = time.monotonic()
    response = client.post(f"/api/v2/projects/{project}/imports", headers=headers, files=files)
    elapsed = time.monotonic() - started
    assert response.status_code in (413, 422), response.text
    assert elapsed < 120, elapsed
    assert h.photo_rows(client, headers, project) == {}
    # The project still takes an ordinary import afterwards.
    _, view = upload(client, headers, project, [("after.png", encode("PNG"))])
    assert view["state"] == "done" and view["import"]["added"] == 1, view


@pytest.mark.parametrize("name", ["a\x01b.png", "esc\x1b[31m.png", "del\x7f.png", "tab\tname.png", "line\nname.png",
                                  "c:drive.png", "../up.png", "OK/../../up.png", "/absolute.png",
                                  "가" * 81 + ".png"])
def test_control_characters_and_path_syntax_in_a_name_refuse_the_request(team, name):
    client, headers, _ = team
    project = h.create_project(client, headers, "이름 거절")
    response = client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                           files=[("files", ("x.png", encode("PNG"), "image/png"))], data={"relativePaths": [name]})
    assert response.status_code == 422 and response.json()["code"] == "invalid_path", response.text
    assert h.photo_rows(client, headers, project) == {}


def test_reserved_device_names_and_invisible_characters_are_kept_as_data(team):
    client, headers, root = team
    project = h.create_project(client, headers, "예약 이름")
    names = ["CON.png", "nul.jpg", "AUX.png", "COM1.png", "LPT1.bmp", "photo‮gnp.png", "zero​width.png",
             "trailing .png"]
    named = [(name, encode(FORMATS["." + name.rsplit(".", 1)[1]], color=(index * 20, 10, 10)))
             for index, name in enumerate(names)]
    _, view = upload(client, headers, project, named)
    assert view["state"] == "done" and view["import"]["added"] == len(names), view
    assert sorted(row["name"] for row in h.photo_rows(client, headers, project).values()) == sorted(names)
    v2, files = h.catalogue_files(root, project)
    for _, relative in files.values():
        assert (v2 / relative).is_file() and len(relative.split("/")) == 3, relative


def test_markup_and_formulas_in_names_are_data_in_routes_and_text_in_reports(team, trained, monkeypatch, tmp_path):
    from backend.tests.test_api_v2 import png

    client, headers, _ = team
    project, model, _ = trained
    base = f"/api/v2/projects/{project}"
    camera = tmp_path / "camera"
    camera.mkdir()
    for index, name in enumerate(MARKUP):
        (camera / name).write_bytes(png(dot=500 + index * 31))
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"camera": str(camera)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
    run = client.post(f"{base}/models/{model}/inspections/folder", headers=headers, json={"folder": "camera"})
    assert run.status_code == 202, run.text
    jid = run.json()["id"]
    for _ in range(600):
        view = client.get(f"{base}/inspections/{jid}", headers=headers).json()
        if view.get("state") in ("aborted", "completed", "failed", "needs_review"):
            break
        time.sleep(0.1)
    assert view["processed"] == len(MARKUP), view
    listed = client.get(f"{base}/inspections/{jid}/photos", headers=headers)
    assert listed.headers["content-type"].startswith("application/json")
    assert listed.headers.get("x-content-type-options") == "nosniff"
    assert sorted(item["name"] for item in listed.json()["items"]) == sorted(MARKUP)
    report = client.post(f"{base}/inspections/{jid}/reports", headers=headers)
    assert report.status_code in (200, 202), report.text
    rid = report.json()["id"]
    for _ in range(600):
        status = client.get(f"{base}/report-jobs/{rid}", headers=headers).json()
        if status["state"] in ("completed", "failed", "interrupted"):
            break
        time.sleep(0.1)
    assert status["state"] == "completed", status
    html = client.get(f"{base}/report-jobs/{rid}/html", headers=headers)
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    assert "<img src=x" not in html.text and "<svg onload" not in html.text
    assert "&lt;img src=x onerror=alert(1)&gt;" in html.text
    csv_text = client.get(f"{base}/report-jobs/{rid}/csv", headers=headers).content.decode("utf-8-sig")
    for name in MARKUP[2:]:
        assert name not in [cell.strip('"') for line in csv_text.splitlines() for cell in line.split(",")]
    book = zipfile.ZipFile(io.BytesIO(client.get(f"{base}/report-jobs/{rid}/xlsx", headers=headers).content))
    sheets = [book.read(name).decode("utf-8") for name in book.namelist() if name.startswith("xl/worksheets/")]
    assert sheets and not [sheet for sheet in sheets if "<f>" in sheet or "<f " in sheet], "a formula cell"
    raw = client.get(f"{base}/inspections/{jid}/results.csv", headers=headers).content.decode("utf-8-sig")
    assert not any(cell.strip('"').startswith(("=", "+", "-", "@")) for line in raw.splitlines()[1:]
                   for cell in line.split(","))


def test_an_oversized_or_deeply_nested_archive_is_refused_and_leaves_nothing_behind(tmp_path):
    from backend.engine.dataset_archive_input import MAX_TOTAL_BYTES, ArchiveRefused, extract_dataset_archive

    def patched(path, entries, offsets, value):
        """Rewrite size fields of every central directory record (the archive then declares other sizes)."""
        data = bytearray(path.read_bytes())
        at = 0
        for _ in range(entries):
            at = data.index(b"PK\x01\x02", at)
            for offset in offsets:
                data[at + offset:at + offset + 4] = struct.pack("<I", value)
            at += 4
        path.write_bytes(bytes(data))

    archives = {}
    archives["ratio"] = tmp_path / "ratio.zip"
    with zipfile.ZipFile(archives["ratio"], "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("OK/zeros.png", b"\0" * (64 * 1024 * 1024))
    archives["oversized"] = tmp_path / "oversized.zip"
    with zipfile.ZipFile(archives["oversized"], "w") as archive:
        for index in range(9):
            archive.writestr(f"OK/{index}.png", encode("PNG"))
    patched(archives["oversized"], 9, (20, 24), 0xFFFFFFF0)  # nine stored entries of 4 GiB each
    assert 9 * 0xFFFFFFF0 > MAX_TOTAL_BYTES
    archives["understated"] = tmp_path / "understated.zip"
    with zipfile.ZipFile(archives["understated"], "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("OK/c.png", b"\0" * 4096 + encode("PNG"))
    patched(archives["understated"], 1, (24,), 16)  # declares 16 bytes
    archives["deep"] = tmp_path / "deep.zip"
    with zipfile.ZipFile(archives["deep"], "w") as archive:
        archive.writestr("/".join(["d"] * 2000) + "/x.png", encode("PNG"))
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("OK/a.png", encode("PNG"))
    archives["nested"] = tmp_path / "nested.zip"
    with zipfile.ZipFile(archives["nested"], "w") as archive:
        archive.writestr("OK/level0.zip", inner.getvalue())
        archive.writestr("OK/b.png", encode("PNG"))
    # Each archive is refused by its own check, not by whichever later step trips over it first. CPython's zipfile
    # stops reading at the declared size and then fails the CRC, so an understated header is refused there; the
    # extractor's own byte counter is a second guard that this interpreter never reaches.
    reasons = {"ratio": "zip bomb", "oversized": "expands beyond", "understated": "Bad CRC-32|larger than its archive",
               "deep": "could not be extracted", "nested": "Unexpected file type"}
    for kind, path in archives.items():
        target = tmp_path / f"out-{kind}"
        with pytest.raises(ArchiveRefused, match=reasons[kind]):
            extract_dataset_archive(path, target)
        assert not target.exists(), kind
        assert not list(tmp_path.glob(f".out-{kind}*")), f"{kind}: staging left behind"
