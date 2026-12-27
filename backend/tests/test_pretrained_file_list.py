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
# The file for rotated boxes. The branch fx-evalinput-1 lets the command approve it; the page does not list it yet.
ROTATED_BOX_FILE = "3d259462916d07ec32c0c777eae8f48986497df625e8830070e80ab4fb1bccf2"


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
    # ROTATED_BOX_FILE leaves this line together with the expected failure below.
    assert {row["sha256"] for row in rows} == approved_by_command - {ROTATED_BOX_FILE}
    assert [row["recipe"] for row in rows] == list(training_recipes.PINNED_WEIGHTS)
    assert "yolox_s" in training_recipes.PINNED_WEIGHTS and set(pretrained_registry.RECIPES) == {r["recipe"] for r in rows}
    # A screen that asks for "the detection file" takes the first one: it must be the one an installation needs.
    first = next(row for row in rows if row["task"] == "detection")
    assert first["recipe"] == "yolox_tiny"
    assert all(row["source"].startswith("https://") and row["sourcePage"].startswith("https://") for row in rows)
    assert all("required" not in row for row in rows)


@pytest.mark.xfail(strict=True, reason="fx-evalinput-1 brings the rotated-box file to the command; its merge has to list "
                                       "the file on the page as well, then this mark and ROTATED_BOX_FILE go")
def test_the_page_lists_the_rotated_box_file(server):
    api, _ = server
    assert ROTATED_BOX_FILE in {row["sha256"] for row in api.get(PAGE).json()["items"]}


def test_both_needed_files_leave_nothing_to_attend_to_without_the_optional_one(server, files):
    api, cache = server
    for recipe in training_recipes.DENSE_WEIGHTS:
        name, data = files[recipe]
        (cache / name).write_bytes(data)
        api.post(f"{PAGE}/{recipe}/approval", json={"licenceNote": NOTE}).raise_for_status()
    assert states(api) == {"yolox_tiny": "approved", "segnext_t": "approved", "yolox_s": "missing"}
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
