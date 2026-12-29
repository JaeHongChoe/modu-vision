import csv
import io
import json
import os
import subprocess
import sys
import time
import zipfile

from backend.tests.test_api_v2 import png


def verify_inspection_package(api, base, job, tmp, judged, image=None):
    image = png() if image is None else image
    model = f"{base}/models/{job}"
    assert (
        api.post(model + "/inspections/folder", json={"folder": str(tmp)}).status_code
        == 404
    )
    response = api.post(
        model + "/inspections/upload",
        files=[("files", ("photo.png", image)), ("files", ("error.png", b"invalid"))],
    )
    assert response.status_code == 202, response.text
    run = base + "/inspections/" + response.json()["id"]
    for _ in range(200):
        summary = api.get(run).json()
        if summary["state"] in ("completed", "failed"):
            break
        time.sleep(0.2)
    assert summary["state"] == "completed" and summary["processed"] == 2, summary
    page = api.get(run + "/photos", params={"limit": 1}).json()
    assert page["items"][0]["verdict"] == judged["verdict"]
    if "enhancement" in judged:
        assert page["items"][0]["enhancement"] == judged["enhancement"]
        assert summary["policy"]["enhancement"] == judged["enhancement"]
    assert api.get(run + "/photos/1/image?overlay=true").content.startswith(b"\xff\xd8")
    error = api.get(
        run + "/photos", params={"after": page["nextCursor"], "verdict": "REVIEW"}
    ).json()["items"][0]
    assert error["reason"] in ("unreadable", "processing_failed")
    reviewed = api.post(run + "/photos/2/decision", json={"decision": "NG"}).json()
    assert (
        reviewed["decision"] == "NG" and reviewed["reviewer"] and reviewed["reviewedAt"]
    )
    assert (
        api.post(run + "/photos/2/decision", json={"decision": "OK"}).status_code == 409
    )
    data = api.get(run + "/results.csv").content
    assert data.startswith(b"\xef\xbb\xbf")
    assert (
        list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))[1]["수정 판정"]
        == "불합격"
    )
    response = api.get(model + "/package")
    assert response.status_code == 200, response.text[:100]
    root = tmp / "standalone"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        archive.extractall(root)
        names = set(archive.namelist())
    readme = (root / "README.txt").read_text(encoding="utf-8")
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    # 받는 사람이 서버 없이 쓸 수 있도록: 모델 이름·번호, 설치·실행, 결과 읽기, 들어 있는 모든 파일
    assert meta["modelDisplayName"] in readme and f"모델 번호: {meta['modelNumber']}" in readme
    assert not meta["modelNumber"].startswith("job_") and len(meta["modelNumber"]) == 6
    assert "pip install -r requirements.txt" in readme and "python predict.py" in readme
    assert "REVIEW" in readme and all(name in readme for name in names)
    assert len(readme.encode()) > 1000
    (root / "image.png").write_bytes(image)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "predict.py", "image.png"],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    expected = {
        k: judged[k]
        for k in ("verdict", "prediction", "confidence", "score", "boxes", "alignment", "upright", "enhancement")
        if k in judged
    }
    if expected.get("verdict") == "OK":
        expected["verdict"] = "REVIEW"
    notice = "비운영 검사 · 현장 판정 아님"
    assert bool(meta.get("trial")) == summary["trial"]
    if summary["trial"]:
        assert meta["trialNotice"] == notice and notice in readme
        expected.update(trial=True, trialNotice=notice)
    assert json.loads(result.stdout) == expected
