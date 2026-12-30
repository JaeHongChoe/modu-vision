"""R186. A name is never read as another label's. Case 1 of the other model family, through the route of the page
(its card needs modules that are not on this branch), and the direction in which a real miss disappears."""
import json
from pathlib import Path

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import designation, store
from backend.tests.stored_answers import classified
from backend.tests.evaluation_record import measured_files
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import DESIGNATED, model_pass, project_of, stand_in, terminal, upload

LABELS = ["양품", "균열", "오염", "파손"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("cells,renames,before", [
    # 오염 한 장을 균열로 분류했습니다. 학습 당시에는 두 종류 모두 불량이었습니다.
    ([[100, 0, 0, 0], [0, 30, 0, 0], [0, 1, 29, 0], [0, 0, 0, 40]],
     (("균열", "금"), ("오염", "얼룩"), ("양품", "균열"), ("균열", "오염")), ("OK", "합격", 0, 100)),
    # 균열 두 장을 양품으로 분류했습니다. 양품이 그 이름을 가져가면 놓친 불량 두 장이 사라집니다.
    ([[100, 0, 0, 0], [2, 28, 0, 0], [0, 0, 30, 0], [0, 0, 0, 40]],
     (("균열", "금"), ("양품", "균열")), None),
], ids=["other-family", "real-miss"])
@pytest.mark.parametrize("photos", [False, True], ids=["table", "photos"])
def test_renames_alone_change_no_count_and_no_verdict(server, monkeypatch, cells, renames, before, photos):  # noqa: F811
    app, client = server
    pid = client.post("/api/v2/projects", json=dict(name="이름 변경")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    for label in LABELS:
        client.post(base + "/labels", json=dict(name=label)).raise_for_status()
    client.patch(base, headers=seen(client, base), json=dict(normalLabel="양품")).raise_for_status()
    project, mid = project_of(app, pid), "job_sample"
    root = Path(project["models_dir"]) / mid
    root.mkdir(parents=True)
    (root / "weights.bin").write_bytes(b"stand-in")
    (root / "model_meta.json").write_text(json.dumps(dict(classes=LABELS)), encoding="utf-8")
    result = dict(classified(LABELS, cells), readUpright=True)
    if photos:
        calls = [(truth, prediction) for truth, row in zip(LABELS, cells) for prediction, n in zip(LABELS, row)
                 for _ in range(n)]
        rows = [dict(photoId=f"x{i}", truth=t, prediction=p, confidence=.99) for i, (t, p) in enumerate(calls)]
        result.update(predictionRows=rows, mistakes=[dict(row, photo=dict(id=row["photoId"])) for row in rows
                                                     if row["truth"] != row["prediction"]])
    with store.transaction(project) as state:
        state["photoTombstones"] = {f"x{i}": f"{i:064x}" for i in range(400)}
        store.add_job(state, mid, "training", last_state="done", **measured_files(root))
        state["jobs"][mid]["frozenResults"] = result
        state.update(activeModelId=mid, designationHistory=[dict(DESIGNATED, modelId=mid)])
    stand_in(monkeypatch, lambda name: dict(model_pass(name), prediction="양품"))
    run = upload(client, base, ["part.png"], mid)
    assert terminal(client, run)["processed"] == 1

    def current():
        facts = designation.stored_pass_facts(project, store.read_state(project), mid)
        return (photo(client, run)["verdict"], ledger(client, base)[run_id(run) + "-1"]["verdict"],
                facts["missed"], facts["defects"])

    start = current()
    assert start == before or before is None and start[2:] == (2, 100)
    for old, new in renames:
        reply = client.patch(base + "/labels/" + old, json=dict(name=new))
        assert current() == start, (old, new, reply.text)
        if old == "양품":
            assert reply.status_code == 409 and reply.json()["code"] == "label_name_used", reply.text
            assert "다른 이름표가 쓰던 이름" in reply.json()["message"]
            return
        reply.raise_for_status()
    raise AssertionError("양품 이름표가 균열의 옛 이름을 가져갔습니다.")
