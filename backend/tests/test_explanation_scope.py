"""A class map needs a call made in this evaluation."""
import pytest

from backend.api.v2 import model_manifests, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_explain_2026_12_20 import JOB, PID, saved_result


@pytest.mark.parametrize("case,code,sentence", [
    ("validation", "not_evaluated", "이 사진은 이번 평가 대상에 포함되지 않았습니다."),
    ("missing_call", "no_prediction", "판정하지 못한 사진은 표시할 수 없습니다."),
    ("missing_row", "no_prediction", "판정하지 못한 사진은 표시할 수 없습니다."),
])
def test_explanation_distinguishes_another_split_from_an_unanswered_photo(server, monkeypatch, case, code, sentence):
    project, _, path, _, url = saved_result(*server, monkeypatch, "plain")
    validation = "p_" + "2" * 32
    photos = {PID: dict(split="test", label="OK", file="quadrants.png"),
              validation: dict(split="val", label="OK", file="validation.png")}
    store.photo_path(project, photos[validation]).write_bytes(path.read_bytes())
    digest = model_manifests.freeze(project, dict(photos=photos), {})
    with store.edit_job(project, JOB) as job:
        job.update(manifestDigest=digest, frozenSource=str(model_manifests.directory(project, digest) / "photos"))
        job["photos"]["OK/validation.png"] = validation
        if case == "missing_call":
            del job["evaluation"]["predictionRows"][0]["prediction"]
        elif case == "missing_row":
            job["evaluation"]["predictionRows"] = []

    request = url.replace(PID, validation) if case == "validation" else url
    response = server[1].get(request)
    response.raise_for_status()
    answer = response.json()
    assert not answer["available"] and answer["mapUrl"] is None and answer["target"] is None
    assert (answer["reasonCode"], answer["reason"]) == (code, sentence)
    image = server[1].get(request + "/map.png")
    assert image.status_code == 422 and sentence in image.text
