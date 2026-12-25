"""Generated JPEGs through both collectors and the actual line HTTP client."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import threading
import time

import numpy as np
from PIL import Image
import pytest
import zxingcpp as zx

import collector
import doctor
import gateway
import line_platform
from linesim import InferenceStub
from modu_line import Client, Decision
from part_code import decode
from proven_gateway import proven  # noqa: F401 (stand-in for capture evidence)
from test_collector import ScriptedSource


def photo(*values, kind="QRCode", size=(960, 540)):
    image = Image.new("L", size, 255)
    for index, value in enumerate(values):
        code = zx.create_barcode(value, getattr(zx.BarcodeFormat, kind))
        symbol = Image.fromarray(np.asarray(zx.write_barcode_to_image(code, scale=4)))
        image.paste(symbol, (30 + 400 * index, 50))
    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    return output.getvalue()


@pytest.mark.parametrize("kind", ["DataMatrix", "QRCode", "Code128"])
def test_formats(kind):
    assert decode(photo("P-1234", kind=kind)) == ("P-1234", None)


def test_multiple_marks_and_invalid_identity():
    assert decode(photo("A", "B")) == (None, "code_conflict")
    assert decode(photo("A", "A")) == ("A", None)
    for value in (" A", "A\nB", "x" * 129):
        assert decode(photo(value)) == (None, "code_unreadable")


def declared(*symbols):
    """QR codes from (data, ECI) pairs; bytes data with an ECI, text data without one."""
    image = Image.new("L", (360 * len(symbols) + 40, 400), 255)
    for index, (data, eci) in enumerate(symbols):
        code = zx.create_barcode(data, zx.BarcodeFormat.QRCode, **({"eci": eci} if eci else {}))
        image.paste(Image.fromarray(np.asarray(zx.write_barcode_to_image(code, scale=6))), (30 + 360 * index, 40))
    output = BytesIO()
    image.save(output, format="JPEG", quality=95)
    return output.getvalue()


@pytest.mark.parametrize("symbols,expected", [
    ([(b"P-1", 26)], ("P-1", None)),
    ([(b"P-1", 27)], ("P-1", None)),
    ([(b"P-1", 26), (b"P-1", 26)], ("P-1", None)),
    ([("A\\B", None)], ("A\\B", None)),
    ([(b"P-1", 3)], (None, "code_conflict")),          # ISO 8859-1: another reader's text may differ
    ([(b"\xc3\xa9", 3), (b"\xc3\xa9", 26)], (None, "code_conflict")),
    ([(b"P-1", 26), ("P-1", None)], (None, "code_conflict")),  # same bytes, different declaration
    ([("\u00e9", None)], (None, "code_conflict")),    # written as one ISO 8859-1 byte, not UTF-8
])
def test_a_code_is_its_bytes_and_their_declared_encoding(symbols, expected):
    assert decode(declared(*symbols)) == expected


def deliver(folder, mode, jpeg, code_only=False):
    source = ScriptedSource()
    spool = collector.Spool(folder, mode, code_only=code_only)
    armed = spool.armed()
    # A camera that has been running: earlier frames verified its clock before the part was armed.
    source.warm(armed.armed_at if armed else time.monotonic())
    source.shot(time.monotonic(), jpeg=jpeg)
    camera = collector.Collector(source, spool, trigger="hardware")
    for _ in range(len(source.queue)):
        camera.step()
    assert camera.delivered


@pytest.mark.parametrize("mode,primary,other,expected,reason", [
    ("photo", ("A",), None, "A", None),
    ("camera", (), "B", "B", None),
    ("both", ("B",), "B", "B", None),
    ("photo", (), None, None, "code_unreadable"),
    ("photo", ("A", "B"), None, None, "code_conflict"),
    ("both", ("A",), "B", None, "code_conflict"),
    ("both", (), "B", None, "code_unreadable"),
    ("camera", (), None, None, "code_unreadable"),
    ("camera", (), "duplicate", None, "second_frame"),
])
def test_http_inspection_and_code_binding(tmp_path, proven, mode, primary, other, expected, reason):  # noqa: F811
    stub = InferenceStub().start()
    stub.default_want = "pass"
    frames = gateway.SpoolFrames(tmp_path, part_code=mode, code_wait=.02)
    inspect = gateway.Inspector(Client(stub.url, "fixture"), frames)
    part = gateway.Part(42, "test-42", time.monotonic() + 5)
    inspect.arm(part)
    armed = collector.Spool(tmp_path, mode).armed()
    try:
        if other:
            deliver(tmp_path, mode, photo(other), True)
            if other == "duplicate":
                extra = collector.Spool(tmp_path, mode, code_only=True)
                assert not extra.deliver(extra.armed(), photo("other"))
        image = photo(*primary)
        deliver(tmp_path, mode, image)
        result = inspect(part)
        assert inspect.confirm(part)
        # A second frame after the last confirmation, before the result reaches the PLC: the
        # part was withdrawn first, so neither camera can add anything for it any more.
        late = [collector.Spool(tmp_path, mode)] + ([collector.Spool(tmp_path, mode, code_only=True)]
                                                     if mode != "photo" else [])
        for camera in late:
            assert camera.armed() is None and not camera.deliver(armed, photo("late"))
        assert not [p.name for p in tmp_path.iterdir() if p.stem == part.token and p.suffix in gateway.SpoolFrames.SECOND
                    and not (p.suffix == ".codeambiguous" and other == "duplicate")]
        assert result.verdict == ("재검" if reason else "합격")
        assert result.reasons == ([reason] if reason else [])
        assert result.part_id == expected
        assert (result.model_id, result.policy_version) == ("test", "v2")
        assert len(stub.records) == 1
        record = stub.records[0]
        assert (record["part"], record["photo"], record["key"]) == (expected, sha256(image).hexdigest(), part.token)
        assert record["verdict"] == "합격"
    finally:
        inspect.close(part)
        stub.stop()
    assert not list(tmp_path.glob("*.photocode")) and not list(tmp_path.glob("*.cameracode"))


@pytest.mark.parametrize("mode", ["photo", "camera", "both"])
def test_a_read_code_alone_is_no_pass(tmp_path, mode):
    """The product as it is: the code names the part of the record, but nothing shows when the photo was exposed."""
    stub = InferenceStub().start()
    stub.default_want = "pass"
    inspect = gateway.Inspector(Client(stub.url, "fixture"), gateway.SpoolFrames(tmp_path, part_code=mode, code_wait=.02))
    part = gateway.Part(42, "test-42", time.monotonic() + 5)
    inspect.arm(part)
    try:
        if mode != "photo":
            deliver(tmp_path, mode, photo("B"), True)
        deliver(tmp_path, mode, photo("B"))
        result = inspect(part)
        assert (result.verdict, result.reasons, result.part_id) == ("재검", ["capture_unproven"], "B")
        assert (stub.records[0]["part"], stub.records[0]["capture"], stub.records[0]["verdict"]) == ("B", "unproven", "재검")
    finally:
        inspect.close(part)
        stub.stop()


@pytest.mark.parametrize("problem", ["wrong_token", "bad_acl", "decoder", "misconfigured", "old_collector"])
def test_no_fallback_to_trigger(tmp_path, problem, monkeypatch):
    mode = None if problem == "misconfigured" else "photo"
    frames = gateway.SpoolFrames(tmp_path, part_code=mode)
    part = gateway.Part(7, "test-7", time.monotonic() + 5)
    frames.arm(part)
    if problem == "decoder":
        monkeypatch.setattr("part_code.read", lambda jpeg: 1 / 0)
    deliver(tmp_path, "photo" if problem != "old_collector" else None, photo("A"))
    path = tmp_path / "test-7.photocode"
    if problem == "wrong_token":
        path.write_text(json.dumps(dict(token="other", code="A", reason=None)), encoding="utf-8")
    if problem == "old_collector":
        path.unlink()
    if problem == "bad_acl":
        def checked(item):
            if item == path:
                raise PermissionError
            return item.read_bytes()
        monkeypatch.setattr(gateway, "read_frame", checked)

    class Endpoint:
        def inspect_bytes(self, jpeg, name, *, request_id, part_id, **_):
            assert part_id is None
            return Decision("합격", [], [], "ac" * 16)

    answer = gateway.Inspector(Endpoint(), frames)(part)
    assert answer.verdict == "재검" and answer.reasons[0].startswith("code_")


@pytest.mark.parametrize("echo", [None, "other", "7"])
def test_code_pass_needs_the_exact_echo(tmp_path, proven, echo):  # noqa: F811
    frames = gateway.SpoolFrames(tmp_path, part_code="photo")
    part = gateway.Part(7, "test-7", time.monotonic() + 5)
    frames.arm(part)
    deliver(tmp_path, "photo", photo("A"))

    class Endpoint:
        def inspect_bytes(self, jpeg, name, *, request_id, part_id, **_):
            assert part_id == "A"
            return Decision("합격", [], [], "ac" * 16, echo)

    with pytest.raises(ValueError, match="pass"):
        gateway.Inspector(Endpoint(), frames)(part)


@pytest.mark.parametrize("windows", [False, True])
def test_doctor_and_camera_paths(tmp_path, monkeypatch, windows):
    path = tmp_path / "camera.toml"
    status = tmp_path / "collector.json"
    program = tmp_path / "camera.exe"
    program.touch()
    path.write_text(f"""spool = '{tmp_path}'
status_file = '{status}'
part_code = "both"
[camera]
kind = "uvc"
ffmpeg = '{program}'
device = 'first'
settle_s = 0.5
[code_camera]
kind = "uvc"
ffmpeg = '{program}'
device = 'second'
settle_s = 0.5
""", encoding="utf-8")
    ctx = doctor.Context(tmp_path / "site.toml", path)
    ctx.config = gateway.Config("modbus-server", "localhost", 1502, "https://localhost/infer",
                                spool=str(tmp_path), part_code="both")
    ctx.camera = collector.load(path)
    monkeypatch.setattr(line_platform, "WINDOWS", windows)
    monkeypatch.setattr(collector, "WINDOWS", windows)
    source = collector._collector(path, ctx.camera, True)
    assert source.spool.code_only and source.status_file == status.with_suffix(".code.json")
    checked = []
    if windows:
        monkeypatch.setattr(line_platform, "require", lambda path, *a, **kw: checked.append(Path(path)))
        line_platform.require_camera(ctx.camera)
        assert checked.count(program) == 2
    for state, expected in [("down", "fail"), ("up", "warn")]:   # a UVC camera runs free: working, but no part passes
        source.camera = state
        source.write_status(force=True)
        assert doctor.part_code_check(ctx)[0] == expected
    ctx.camera["part_code"] = "photo"
    assert doctor.part_code_check(ctx)[0] == "fail"
    path.write_text(path.read_text(encoding="utf-8").split("[code_camera]")[0], encoding="utf-8")
    with pytest.raises(ValueError):
        collector.load(path)


def test_windows_camera_passwords_are_isolated(tmp_path, monkeypatch):
    import os
    import windows_service

    monkeypatch.setattr(windows_service, "private_file", lambda path, reader: reader == line_platform.COLLECTOR)
    monkeypatch.setenv("MODU_CAMERA_PASSWORD", "stale")
    monkeypatch.setenv("MODU_CODE_CAMERA_PASSWORD", "stale")
    (tmp_path / "camera.env").write_text("FIRST=one\nSECOND=two\n", encoding="utf-8")
    windows_service.load_environment("collector", tmp_path, "FIRST", "SECOND")
    assert os.environ["MODU_CAMERA_PASSWORD"] == "one"
    assert os.environ["MODU_CODE_CAMERA_PASSWORD"] == "two"
    windows_service.load_environment("collector", tmp_path, "FIRST")
    assert "MODU_CODE_CAMERA_PASSWORD" not in os.environ


def test_a_late_second_code_frame_turns_the_pass_into_a_recheck(tmp_path, proven):  # noqa: F811
    """The code camera fires twice for one part, the second frame arriving after the identity was
    read and the server answered: which frame was the part is unknown, so the result is withheld."""
    frames = gateway.SpoolFrames(tmp_path, part_code="camera", code_wait=.02)
    part = gateway.Part(8, "test-8", time.monotonic() + 5)
    frames.arm(part)

    class Endpoint:
        def inspect_bytes(self, jpeg, name, *, request_id, part_id, **_):
            assert part_id == "B"
            return Decision("합격", [], [], "af" * 16, "B", "model", "v1", "criterion", None, "B")

    inspect = gateway.Inspector(Endpoint(), frames)
    try:
        deliver(tmp_path, "camera", photo("B"), True)
        deliver(tmp_path, "camera", photo())
        answer = inspect(part)
        assert answer.verdict == "합격"
        late = collector.Spool(tmp_path, "camera", code_only=True)
        assert not late.deliver(late.armed(), photo("C"))
        assert not inspect.confirm(part)  # the one confirmation, as on the PLC path
    finally:
        inspect.close(part)


def test_a_collector_write_waits_for_the_confirmation_and_then_finds_the_part_withdrawn(tmp_path):
    frames = gateway.SpoolFrames(tmp_path)
    part = gateway.Part(9, "test-9", time.monotonic() + 5)
    frames.arm(part)
    spool = collector.Spool(tmp_path)
    armed = spool.armed()
    written = []
    with line_platform.spool_lock(tmp_path, 1) as held:   # as the gateway holds it while confirming
        assert held
        writer = threading.Thread(target=lambda: written.append(spool.deliver(armed, photo())))
        writer.start()
        time.sleep(.1)
        assert writer.is_alive() and not (tmp_path / "test-9.jpg").exists()
        frames.withdraw(part)
    writer.join(2)
    assert written == [False] and not list(tmp_path.glob("test-9.*"))


def test_a_confirmation_without_the_spool_lock_is_a_recheck(tmp_path):
    frames = gateway.SpoolFrames(tmp_path)
    part = gateway.Part(9, "test-9", time.monotonic() + 5)
    frames.arm(part)
    with line_platform.spool_lock(tmp_path, 1) as held:   # a collector stuck while placing a file
        assert held
        with pytest.raises(gateway.Refused):
            frames.confirm(part)
    assert collector.Spool(tmp_path).armed() is None


@pytest.mark.parametrize("image", [
    "http://localhost:8080/frames/{trigger}.jpg",
    "https://localhost/frame?part={trigger}",
    "http://localhost:8080/frame#{trigger}",
    "HTTP://localhost:8080/frame/{trigger}",
])
def test_a_photo_address_is_refused_and_says_what_to_use(image):
    with pytest.raises(ValueError, match="카메라 수집기와 spool"):
        gateway.Config("modbus-server", "localhost", 1502, "https://localhost/infer", image=image)


def test_only_one_readable_code_names_a_part_without_identity(tmp_path):
    from gateway import Part, SpoolFrames
    frames = SpoolFrames(tmp_path, part_code="both")
    part = Part(1, "run-1-1", time.monotonic() + 5)

    def sidecar(suffix, code, reason=None, token=part.token):
        (tmp_path / f"{part.token}.{suffix}").write_text(
            json.dumps(dict(token=token, code=code, eci=None, reason=reason)), encoding="utf-8")

    assert frames.seen_code(part) is None
    sidecar("cameracode", "X")
    assert frames.seen_code(part) == "X"
    sidecar("photocode", None, "code_unreadable")
    assert frames.seen_code(part) == "X"
    sidecar("photocode", "Y")
    assert frames.seen_code(part) is None
    sidecar("photocode", "X")
    sidecar("cameracode", "Y", token="run-0-0")   # another part's file never names this one
    assert frames.seen_code(part) == "X"
