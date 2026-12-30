"""Controlled interleavings for R736. Compare the shipped watch and the same look between number and finish."""
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import drift_gate, drift_watch as watch, line_originals
from backend.tests import test_card_ends_no_model_hold_2026_12_29 as cards
from backend.tests import test_crosscheck_drift_round3_2026_12_22 as copies
from backend.tests.test_card_ends_no_model_hold_2026_12_29 import (
    confirmed_line, held, line, own_pass, reviewers, sender, session, site,
)
from backend.tests.test_crosscheck_paths import watching
from backend.tests.test_team_server import team

pytestmark = pytest.mark.usefixtures("opened_release", "line_passes")


@pytest.fixture(autouse=True)
def moment(monkeypatch, request):
    variant = request.node.callspec.params["sample"]
    usage = shutil.disk_usage(".")
    assert usage.free == 600 * 1024**3
    if variant == "low":
        free = usage.total // 5 - 1
        monkeypatch.setattr(shutil, "disk_usage", lambda path: usage._replace(free=free, used=usage.total - free))
    finish, post, unwatched = drift_gate.finish, TestClient.post, watch.unwatched

    def concurrent(folder, number, *args, **kwargs):
        if kwargs.get("full") is None:
            key = kwargs["confirmed"][-1]
            print("fixture look", number, "stream", key.partition(":")[0], "key length", len(key))
            if variant == "overlap" or (variant == "key" and key.startswith("line:") and len(key) > 5):
                watch.tick(folder, force=True)
                print("newer look", (drift_gate.read(folder).get("look") or {}).get("model"))
        finish(folder, number, *args, **kwargs)

    def reason(*args, **kwargs):
        answer = unwatched(*args, **kwargs)
        if answer:
            print("watch", answer)
        return answer

    def infer(self, url, *args, **kwargs):
        response = post(self, url, *args, **kwargs)
        if url.endswith("/infer") and response.is_success:
            answer = response.json()
            print("verdict", answer["verdict"], answer["reasons"])
            if variant == "low" and answer["verdict"] == "합격":
                assert line_originals.drain()
                info = self.get(url.split("/models/")[0] + "/line-originals/" + answer["decisionId"]).json()
                assert info.get("reason") == "disk_low", info
        return response

    monkeypatch.setattr(watch, "unwatched", reason)
    monkeypatch.setattr(drift_gate, "finish", concurrent)
    monkeypatch.setattr(TestClient, "post", infer)


@pytest.mark.usefixtures("real_watch")
@pytest.mark.parametrize("sample", ["low", "overlap", *range(10)])
def test_finished_copy(watching, monkeypatch, sample):
    copies.test_finished_copy(watching, monkeypatch, "baseline")


@pytest.mark.parametrize("sample", ["low", "overlap", *range(30)])
def test_held_card(held, sample):
    cards.test_the_last_photo_of_a_new_defect_label(held, "patch_photo")


@pytest.mark.parametrize("sample", ["low", "overlap", "key", *range(15)])
@pytest.mark.parametrize("tool", ["delete_inspection", "undo_inspection"])
def test_replay(session, sender, tool, sample):
    cards.test_line_pass_held_by_file_name(session, sender, tool)


@pytest.mark.parametrize("sample", ["low", "overlap"])
def test_previous_preparation(site, monkeypatch, sample):
    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_line_prerequisites_2026_12_22 import line_key
    place = site(cards.OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (cards.OLD, .99))
    cards.Held(place, line_key(place.api, place.base, "검사"))
