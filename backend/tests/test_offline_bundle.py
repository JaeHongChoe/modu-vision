import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

OFFLINE = Path(__file__).resolve().parents[2] / "deploy" / "offline"


def load(name):
    spec = importlib.util.spec_from_file_location(name, OFFLINE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("change", ["replace", "remove", "add", "mode", "link"])
def test_manifest_refuses_modified_extraction(tmp_path, change):
    inventory = load("inventory")
    root = tmp_path / "bundle"
    root.mkdir()
    payload = root / "file"
    payload.write_text("original", encoding="utf-8")
    (root / "link").symlink_to("file")
    (root / inventory.MANIFEST).write_text(
        json.dumps({"files": inventory.snapshot(root)}), encoding="utf-8")
    inventory.verify(root)
    if change == "replace":
        payload.write_text("modified", encoding="utf-8")
    elif change == "remove":
        payload.unlink()
    elif change == "add":
        (root / "unexpected").touch()
    elif change == "mode":
        payload.chmod(payload.stat().st_mode ^ 0o100)
    elif change == "link":
        (root / "link").unlink()
        (root / "link").symlink_to("../outside")
    with pytest.raises(ValueError, match="integrity check failed|Link escapes bundle"):
        inventory.verify(root)


@pytest.mark.parametrize("expression, expected", [
    ("MIT OR BSD-3-Clause", True),
    ("Apache Software License", True),
    ("MIT OR GPL-3.0-only", False),
    ("MIT AND LGPL-2.1-only", False),
    ("UNKNOWN", False),
    ("NVIDIA Proprietary", False),
])
def test_policy_fails_closed(expression, expected):
    sbom = load("sbom")
    assert sbom.allowed(expression, {"MIT", "BSD-3-Clause", "Apache-2.0"}) == expected


@pytest.mark.parametrize("device, option", [
    ("cpu", "--anomaly"), ("cpu", "--rfdetr"), ("cpu", "--typo"), ("auto", "--no-init"),
])
def test_installer_refuses_unsupported_options_before_touching_disk(tmp_path, device, option):
    destination = tmp_path / "install"
    result = subprocess.run([str(OFFLINE / "install"), str(destination), device, option],
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 2
    assert "Usage:" in result.stderr
    assert not destination.exists()


def test_review_requires_matching_artifact_and_distributed_text(tmp_path):
    import hashlib

    sbom = load("sbom")
    item = dict(name="example", version="1", license="BSD", source="upstream",
                scope="python", sha256="wheel", notices=["LICENSE"])
    path = tmp_path / "LICENSE"
    path.write_bytes(b"copyright and terms")
    review = dict(path="pkg.dist-info/LICENSE", artifact="wheel",
                  notice_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    reviews = {("example", "1", "BSD", "upstream"): review}
    assert sbom.reviewed_notice(item, reviews, tmp_path) == review
    assert sbom.reviewed_notice(dict(item, sha256="different"), reviews, tmp_path) is None
    assert sbom.reviewed_notice(dict(item, notices=[]), reviews, tmp_path) is None
    path.write_bytes(b"changed")
    assert sbom.reviewed_notice(item, reviews, tmp_path) is None


def test_offline_backend_lock_omits_gui_opencv_and_keeps_headless():
    repo = OFFLINE.parents[1]
    lock = repo / "build" / "ci" / "requirements-ubuntu-py313-cpu.lock"
    result = subprocess.run(
        ["awk", "/^[^[:space:]#]/ {omit = ($0 ~ /^(ultralytics|ultralytics-thop|opencv-python)==/)} !omit", str(lock)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    assert "opencv-python==" not in result.stdout
    assert "ultralytics==" not in result.stdout
    assert "opencv-python-headless==" in result.stdout
