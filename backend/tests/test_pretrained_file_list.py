"""The administrator's page lists the pretrained files that deploy/register-pretrained approves, and one list feeds both.

Nothing here downloads or needs a published file: small made-up files stand in for them, each with its own digest.
"""
import hashlib
import sys

import pytest
from fastapi.testclient import TestClient

from backend import pretrained_registry, team_pretrained
from backend.engine import training_recipes

PAGE = "/api/v2/server/pretrained"
NOTE = "시험 파일의 사용 조건 확인"


class EveryDigest(str):
    """An SHA-256 argument that matches no file and notes each digest the command compares it with."""

    def __new__(cls):
        self = super().__new__(cls, "0" * 64)
        self.compared = []
        return self

    __hash__ = str.__hash__

    def __eq__(self, other):
        self.compared.append(other)
        return False

    def __ne__(self, other):
        self.compared.append(other)
        return True


def command(monkeypatch, digest):
    monkeypatch.setattr(sys, "argv", ["register-pretrained", digest, "--licence-note", NOTE])
    team_pretrained.main()


@pytest.fixture
def server(tmp_path, monkeypatch):
    from backend.main import create_app

    cache = tmp_path / "weights"
    cache.mkdir()
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "user_data"))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    monkeypatch.delenv("MODU_RFDETR_OBB_WEIGHTS", raising=False)
    app = create_app(project_dir=str(tmp_path / "projects"))
    return TestClient(app, headers={"X-Vision-Token": app.state.api_token}), cache


@pytest.fixture
def files(monkeypatch):
    """Stand-ins of a few bytes for every pinned file, under the pinned names."""
    contents = {}
    for recipe, (name, _) in list(training_recipes.PINNED_WEIGHTS.items()):
        contents[recipe] = name, f"stand-in for {recipe}".encode()
        pin = name, hashlib.sha256(contents[recipe][1]).hexdigest()
        monkeypatch.setitem(training_recipes.PINNED_WEIGHTS, recipe, pin)
        if recipe in training_recipes.DENSE_WEIGHTS:
            monkeypatch.setitem(training_recipes.DENSE_WEIGHTS, recipe, pin)
    return contents


def states(api):
    return {row["recipe"]: row["state"] for row in api.get(PAGE).json()["items"]}


def test_the_page_lists_the_files_the_command_approves(server, monkeypatch, capsys):
    api, _ = server
    asked = EveryDigest()
    with pytest.raises(SystemExit):
        command(monkeypatch, asked)
    capsys.readouterr()
    approved_by_command = {d for d in asked.compared if len(d) == 64}  # the argument parser compares its "--" as well
    rows = api.get(PAGE).json()["items"]
    assert {row["sha256"] for row in rows} == approved_by_command
    assert [row["recipe"] for row in rows] == list(training_recipes.registration_files())
    assert "yolox_s" in training_recipes.PINNED_WEIGHTS and set(pretrained_registry.RECIPES) == {r["recipe"] for r in rows}
    # A screen that asks for "the detection file" takes the first one: it must be the one an installation needs.
    first = next(row for row in rows if row["task"] == "detection")
    assert first["recipe"] == "yolox_tiny"
    assert all(row["source"].startswith("https://") and row["sourcePage"].startswith("https://") for row in rows)
    assert all("required" not in row for row in rows)


def test_the_page_lists_the_rotated_box_file(server):
    api, _ = server
    assert training_recipes.RFDETR_OBB_WEIGHTS[1] in {row["sha256"] for row in api.get(PAGE).json()["items"]}


def test_both_needed_files_leave_nothing_to_attend_to_without_the_optional_one(server, files):
    api, cache = server
    for recipe in training_recipes.DENSE_WEIGHTS:
        name, data = files[recipe]
        (cache / name).write_bytes(data)
        api.post(f"{PAGE}/{recipe}/approval", json={"licenceNote": NOTE}).raise_for_status()
    assert states(api) == {"yolox_tiny": "approved", "segnext_t": "approved", "yolox_s": "missing", "rfdetr_nano_obb": "missing"}
    summary = api.get("/api/v2/server/admin-summary").json()["pretrained"]
    assert (summary["approved"], summary["total"]) == (2, 2)
    assert summary["states"] == {"detection": "approved", "segmentation": "approved"}


def test_a_missing_needed_file_still_counts_when_the_optional_one_is_approved(server, files):
    api, cache = server
    name, data = files["yolox_s"]
    (cache / name).write_bytes(data)
    api.post(f"{PAGE}/yolox_s/approval", json={"licenceNote": NOTE}).raise_for_status()
    summary = api.get("/api/v2/server/admin-summary").json()["pretrained"]
    assert (summary["approved"], summary["total"]) == (0, 2)
    assert summary["states"] == {"detection": "missing", "segmentation": "missing"}


@pytest.mark.parametrize("recipe", sorted(training_recipes.PINNED_WEIGHTS))
def test_every_listed_file_is_approved_by_the_command_and_by_an_upload(server, files, monkeypatch, capsys, recipe):
    api, cache = server
    name, data = files[recipe]
    digest = hashlib.sha256(data).hexdigest()
    (cache / name).write_bytes(data)
    assert states(api)[recipe] == "unapproved"
    command(monkeypatch, digest)
    assert name in capsys.readouterr().out
    row = next(r for r in api.get(PAGE).json()["items"] if r["recipe"] == recipe)
    assert (row["state"], row["approvedVia"], row["licenceNote"]) == ("approved", "command", NOTE)

    (cache / name).unlink()
    (cache / f"{digest}.approval.json").unlink()
    assert states(api)[recipe] == "missing"
    upload = api.post(f"{PAGE}/{recipe}/uploads", json={"fileName": name, "sizeBytes": len(data)}).json()["uploadId"]
    api.put(f"{PAGE}/uploads/{upload}?offset=0", content=data,
            headers={"Content-Type": "application/octet-stream"}).raise_for_status()
    done = api.post(f"{PAGE}/uploads/{upload}/complete", json={"licenceNote": NOTE})
    assert done.status_code == 200, done.text
    row = next(r for r in done.json()["items"] if r["recipe"] == recipe)
    assert (row["state"], row["approvedVia"]) == ("approved", "upload")


@pytest.mark.parametrize("ground", ["", "   ", "\n\t "], ids=["empty", "spaces", "line-breaks"])
@pytest.mark.parametrize("recipe", sorted(training_recipes.PINNED_WEIGHTS))
def test_an_empty_ground_approves_no_file_on_either_way(server, files, recipe, ground):
    api, cache = server
    name, data = files[recipe]
    upload = api.post(f"{PAGE}/{recipe}/uploads", json={"fileName": name, "sizeBytes": len(data)}).json()["uploadId"]
    api.put(f"{PAGE}/uploads/{upload}?offset=0", content=data,
            headers={"Content-Type": "application/octet-stream"}).raise_for_status()
    refused = api.post(f"{PAGE}/uploads/{upload}/complete", json={"licenceNote": ground})
    assert (refused.status_code, refused.json()["code"]) == (422, "licence_note_required")
    assert states(api)[recipe] == "missing"

    (cache / name).write_bytes(data)
    refused = api.post(f"{PAGE}/{recipe}/approval", json={"licenceNote": ground})
    assert (refused.status_code, refused.json()["code"]) == (422, "licence_note_required")
    assert states(api)[recipe] == "unapproved"
    assert not list(cache.glob("*.approval.json"))


def test_rotated_approval_reads_only_the_configured_file(server, tmp_path, monkeypatch):
    api, cache = server
    data = b"rotated test file"
    name, digest = "rotated.pt", hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(training_recipes, "RFDETR_OBB_WEIGHTS", (name, digest))
    recipe = "rfdetr_nano_obb"
    (cache / name).write_bytes(data)
    assert states(api)[recipe] == "missing"
    path = tmp_path / name
    path.write_bytes(data)
    monkeypatch.setenv("MODU_RFDETR_OBB_WEIGHTS", str(path))
    assert states(api)[recipe] == "unapproved"
    api.post(f"{PAGE}/{recipe}/approval", json={"licenceNote": NOTE}).raise_for_status()
    assert states(api)[recipe] == "approved" and training_recipes.rotated_weight_state() == "verified"
    path.write_bytes(b"replacement")
    assert states(api)[recipe] == "invalid"


@pytest.mark.parametrize("wide", [False, True])
def test_local_anomaly_file_is_verified_before_replacing_the_installed_one(server, monkeypatch, tmp_path, wide):
    from backend.engine.dense_backbones import BACKBONES, WIDE_RESNET
    _, cache = server
    _, filename, published = WIDE_RESNET if wide else BACKBONES["patch_resnet18"]
    assert team_pretrained.ANOMALY[published] == (filename, 275835296 if wide else 46807446)
    target = tmp_path / "anomaly" / filename
    target.parent.mkdir()
    target.write_bytes(b"previous")
    monkeypatch.setenv("MODU_ANOMALY_WEIGHTS", str(target.with_name(BACKBONES["patch_resnet18"][1])))
    source = tmp_path / "model.safetensors"
    digest = hashlib.sha256(b"accepted").hexdigest()
    monkeypatch.setitem(team_pretrained.ANOMALY, digest, (filename, 8))
    monkeypatch.setattr(sys, "argv", ["register-pretrained", digest, "--source", str(source), "--licence-note", NOTE])
    receipt = cache / f"{digest}.approval.json"
    for bad in (b"short", b"replaced"):
        source.write_bytes(bad)
        with pytest.raises(SystemExit):
            team_pretrained.main()
        assert target.read_bytes() == b"previous" and not receipt.exists()
    source.write_bytes(b"accepted")
    team_pretrained.main()
    assert target.read_bytes() == b"accepted" and receipt.is_file()
