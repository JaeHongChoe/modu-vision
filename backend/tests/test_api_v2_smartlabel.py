import base64
import io

import pytest
from PIL import Image

from backend.api.v2 import smartlabel
from backend.tests.test_api_v2 import create, server, wait
from backend.tests.test_api_v2_segmentation import sample


def test_proposal_review(server, monkeypatch):
    _, api = server
    pid = create(api, "스마트", "segmentation")
    path = f"/api/v2/projects/{pid}"
    job = api.post(path + "/imports", files=sample(1)).json()
    wait(api, pid, job["id"])
    (photo,) = api.get(path + "/photos").json()["items"]
    url = path + "/photos/" + photo["id"] + "/smart-proposal"
    original = api.get(photo["maskUrl"]).content
    for bad in (
        {},
        {"text": "crack"},
        {"negative": [[4, 4]]},
        {"positive": [[999, 0]]},
        {"box": [10, 10, 5, 5]},
    ):
        assert api.post(url, json=bad).status_code == 422
    buf = io.BytesIO()
    mask = Image.new("1", (96, 96))
    mask.putpixel((70, 70), 1)
    mask.save(buf, "PNG")
    monkeypatch.setattr(
        smartlabel,
        "infer",
        lambda req: dict(
            maskPng=base64.b64encode(buf.getvalue()).decode(),
            polygons=[[[70, 70]]],
            tightBox=[70, 70, 1, 1],
            rotatedBox=[[70, 70]] * 4,
            score=0.8,
        ),
    )
    proposal = api.post(url, json={"positive": [[70, 70]]}).json()
    assert api.get(url).json() == proposal
    assert api.get(photo["maskUrl"]).content == original
    decision = url + "/" + proposal["id"]
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.api.v2 import store
    with store.transaction(project_of(server[0], pid)) as state:
        state["labelRenames"] = [["old-pit", "pit"]]
        state["jobs"]["job_before"] = dict(kind="training", last_state="done", evaluation=dict(labels=["old-pit"]))
    refused = api.post(decision, json={"action": "accept", "label": "old-pit"})
    assert (refused.status_code, refused.json()["code"]) == (409, "label_name_used")
    assert "old-pit" in refused.json()["message"] and api.get(photo["maskUrl"]).content == original
    assert (
        api.post(decision, json={"action": "accept", "label": "unknown"}).status_code
        == 422
    )
    assert api.post(decision, json={"action": "accept", "label": "pit"}).json() == {
        "revision": 1
    }
    assert (
        api.post(decision, json={"action": "accept", "label": "pit"}).status_code == 404
    )
    image = Image.open(io.BytesIO(api.get(photo["maskUrl"]).content))
    assert image.getpixel((70, 70)) == image.getpixel((20, 20)) == 1


def test_engine_unavailable(monkeypatch):
    monkeypatch.delenv("MODU_SMARTLABEL_PYTHON", raising=False)
    with pytest.raises(smartlabel.ApiV2Error):
        smartlabel.infer({})


def test_budget_measures_one_component():
    from backend.api.v2.smartlabel_transfer import valid_overlap
    import numpy as np

    mask = np.zeros((24, 24), bool)
    mask[2:6, 2:6] = True
    buf = io.BytesIO()
    Image.fromarray(mask).save(buf, "PNG")
    proposal = {"maskPng": base64.b64encode(buf.getvalue())}
    mask[10:20, 10:20] = True
    assert valid_overlap(proposal, mask)
    assert not valid_overlap(proposal, ~mask)
    assert not valid_overlap(proposal, None)


def test_embedding_cancel_and_scope(server, monkeypatch):
    import threading
    import time

    _, api = server
    project = create(api, "임베딩 작업", "segmentation")
    other = create(api, "다른 프로젝트", "segmentation")
    root = f"/api/v2/projects/{project}"
    url = root + "/smart-embedding-jobs"
    job = api.post(root + "/imports", files=sample(1) + sample(2)).json()
    wait(api, project, job["id"])
    started, release = threading.Event(), threading.Event()

    def embed(req):
        assert req["embed"] and req["digest"]
        started.set()
        assert release.wait(10)
        return {"ready": True}

    monkeypatch.setattr(smartlabel, "infer", embed)
    try:
        res = api.post(url)
        assert res.status_code == 202
        jid = res.json()["id"]
        assert started.wait(5)
        assert api.post(url).status_code == 409
        assert (
            api.get(f"/api/v2/projects/{other}/smart-embedding-jobs/{jid}").status_code
            == 404
        )
        assert api.post(url + "/" + jid + "/cancel").status_code == 200
    finally:
        release.set()
    for _ in range(100):
        info = api.get(url + "/" + jid).json()
        if info["state"] == "stopped":
            break
        time.sleep(0.02)
    assert (info["state"], info["completed"], info["total"]) == ("stopped", 1, 2)
    assert api.post(url + "/" + jid + "/cancel").status_code == 409


def test_revision_change_refuses_accept(server, monkeypatch):
    _, api = server
    pid = create(api, "수정 충돌", "segmentation")
    root = f"/api/v2/projects/{pid}"
    wait(api, pid, api.post(root + "/imports", files=sample(1)).json()["id"])
    (photo,) = api.get(root + "/photos").json()["items"]
    url = root + "/photos/" + photo["id"] + "/smart-proposal"
    monkeypatch.setattr(
        smartlabel,
        "infer",
        lambda req: dict(
            maskPng="", polygons=[], tightBox=[0, 0, 1, 1], rotatedBox=[], score=0.9
        ),
    )
    candidate = api.post(url, json={"box": [1, 1, 8, 8]}).json()
    edit = {"revision": 0, "reviewed": True, "base": "current", "strokes": []}
    api.put(photo["maskUrl"], json=edit).raise_for_status()
    assert (
        api.post(
            url + "/" + candidate["id"], json={"action": "accept", "label": "pit"}
        ).status_code
        == 409
    )
    assert (
        api.post(url + "/" + candidate["id"], json={"action": "reject"}).status_code
        == 200
    )
    assert api.get(url).json() is None


def test_single_pixel_cell_extent_with_tile_offset():
    import numpy as np
    from backend.engine.smartlabel.worker import calculate

    class SinglePixel:
        def cached(self, *args):
            return {}

        def predict(self, *args):
            mask = np.zeros((4, 4), dtype=bool)
            mask[2, 1] = True
            return mask, 0.99

    result = calculate(
        SinglePixel(),
        {
            "path": "",
            "digest": "test",
            "size": [12, 12],
            "crop": [5, 3, 9, 7],
            "coords": [[6, 5]],
            "labels": [1],
        },
    )
    assert result["tightBox"] == [6, 5, 1, 1]
    square = {(6, 5), (7, 5), (6, 6), (7, 6)}
    assert set(map(tuple, result["rotatedBox"])) == square
    assert set(map(tuple, result["polygons"][0])) == square


@pytest.mark.parametrize("reply,status,code", [
    ('{"empty":true}', 422, "no_proposal"),
    ('{"error":"engine_failure"}', 503, "smartlabel_unavailable"),
    ("", 503, "smartlabel_unavailable"),
])
def test_worker_empty_reply_and_failures_have_distinct_codes(monkeypatch, reply, status, code):
    from types import SimpleNamespace

    process = SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(reply + "\n"),
                              poll=lambda: None, kill=lambda: None, wait=lambda: None)
    monkeypatch.setattr(smartlabel, "_process", process)
    with pytest.raises(smartlabel.ApiV2Error) as exc:
        smartlabel.infer({})
    assert (exc.value.status, exc.value.code) == (status, code)
    assert (smartlabel._process is None) == (status == 503)


def test_proposal_names_the_kinds_it_would_replace(server, monkeypatch):
    _, api = server
    pid = create(api, "겹친 종류", "segmentation")
    root = f"/api/v2/projects/{pid}"
    wait(api, pid, api.post(root + "/imports", files=sample(1)).json()["id"])
    (photo,) = api.get(root + "/photos").json()["items"]
    url = root + "/photos/" + photo["id"] + "/smart-proposal"
    for x, name in ((2, "scratch"), (40, "dent")):
        api.post(root + "/labels", json={"name": name}).raise_for_status()
        stroke = {"kind": "rectangle", "cls": name, "points": [[x, 60], [x + 20, 80]]}
        revision = api.get(root + "/photos").json()["items"][0]["revision"]
        api.put(photo["maskUrl"], json={"revision": revision, "reviewed": False, "base": "current",
                                        "strokes": [stroke]}).raise_for_status()
    buf = io.BytesIO()
    area = Image.new("1", (96, 96))
    area.paste(1, (45, 65, 55, 75))  # inside "dent" only
    area.save(buf, "PNG")
    monkeypatch.setattr(
        smartlabel,
        "infer",
        lambda req: dict(maskPng=base64.b64encode(buf.getvalue()).decode(), polygons=[], tightBox=[45, 65, 10, 10],
                         rotatedBox=[], score=0.9),
    )
    made = api.post(url, json={"box": [44, 64, 56, 76]}).json()
    assert made["replaces"] == ["dent"]
    assert api.get(url).json() == made


@pytest.fixture
def engine_script(tmp_path, monkeypatch):
    """A stand-in engine: the shell script given is started in place of the engine's Python."""
    def start(body, limit):
        script = tmp_path / "engine"
        script.write_text("#!/bin/sh\n" + body)
        script.chmod(0o755)
        monkeypatch.setenv("MODU_SMARTLABEL_PYTHON", str(script))
        monkeypatch.setattr(smartlabel, "LIMIT_S", limit)
        smartlabel.shutdown()

    yield start
    smartlabel.shutdown()


def ask_at(delays):
    """Send one request at each time and give (seconds it took, code of the refusal or None) for each."""
    import threading
    import time

    results = [None] * len(delays)

    def ask(i, delay):
        time.sleep(delay)
        start = time.monotonic()
        code = None
        try:
            smartlabel.infer({})
        except smartlabel.ApiV2Error as exc:
            code = exc.code
        results[i] = (time.monotonic() - start, code)

    threads = [threading.Thread(target=ask, args=item) for item in enumerate(delays)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return results


def test_a_request_that_waited_is_refused_as_soon_as_the_one_before_ran_into_the_limit(engine_script):
    engine_script("exec sleep 60\n", 2)
    first, second, third = ask_at([0, 1, 1.2])
    assert {code for _, code in (first, second, third)} == {"smartlabel_unavailable"}
    assert 1.9 <= first[0] < 3
    # Refused with the first one, not after a limit of its own.
    assert second[0] < 1.9 and third[0] < 1.7
    # The next request finds a new engine and is not refused for what happened before it.
    (later,) = ask_at([0])
    assert 1.9 <= later[0] < 3


def test_the_wait_for_the_request_before_counts_into_the_limit(engine_script):
    engine_script('while read -r line; do sleep 1.5; echo "{}"; done\n', 2)
    first, second = ask_at([0, 0.2])
    assert first[1] is None and first[0] < 2
    assert second[1] == "smartlabel_unavailable"
    assert 1.9 <= second[0] < 2.6


@pytest.mark.parametrize("body", ["exec sleep 3", "read -r line; printf '{'; exec sleep 3"])
def test_a_blocked_write_or_an_unfinished_line_ends_at_the_same_limit(engine_script, body):
    import time

    engine_script(body + "\n", .5)
    start = time.monotonic()
    with pytest.raises(smartlabel.ApiV2Error) as error:
        smartlabel.infer({"mask": "x" * 2_000_000})
    assert time.monotonic() - start < 1.5
    assert error.value.code == "smartlabel_unavailable" and smartlabel._process is None
    engine_script('read -r line; echo "{}"\n', 1)
    assert smartlabel.infer({}) == {}
