"""Owner-operated, disposable subscription acceptance run. Print only aggregate evidence."""

import json
import os
from pathlib import Path
import secrets
import tempfile
import time


BASE = "/api/v2/assistant"
ORIGIN = "https://subscription.test"


def checked(response):
    response.raise_for_status()
    return response.json()


def run_task(client, kind, message, **kwargs):
    begin = time.monotonic()
    rid = checked(client.post(BASE + "/runs", json={"message": message, **kwargs}))[
        "id"
    ]
    seen, cursor, cancelled = [], 0, False
    while time.monotonic() - begin < 700:
        result = checked(
            client.get(f"{BASE}/runs/{rid}/events", params={"after": cursor})
        )
        cursor = result["cursor"]
        for event in result["events"]:
            seen.append(event)
            if event["type"] == "approval":
                checked(
                    client.post(
                        f"{BASE}/runs/{rid}/approval",
                        json={"requestId": event["requestId"], "approve": False},
                    )
                )
            elif event["type"] == "question":
                labels = result.get("labelChoices", {})
                answer = labels.get(
                    "OK",
                    "OK가 정상, NG가 불량입니다. 빠른 분류 모델로 계속 진행해 주세요.",
                )
                checked(
                    client.post(
                        f"{BASE}/runs/{rid}/answer",
                        json={"requestId": event["requestId"], "answer": answer},
                    )
                )
            elif kind == "cancel" and event.get("modelStarted") and not cancelled:
                checked(client.post(f"{BASE}/runs/{rid}/cancel"))
                cancelled = True
        if result["state"] in {"failed", "budget", "done", "cancelled", "interrupted"}:
            return result["project"], {
                "state": result["state"],
                "seconds": round(time.monotonic() - begin, 2),
                "reportedTokens": [
                    e["usage"] for e in seen if e["type"] == "usage" and "usage" in e
                ],
                "allowance": [e["rateLimits"] for e in seen if "rateLimits" in e],
                "operations": [
                    e["operationId"]
                    for e in seen
                    if e["type"] == "result" and "result" in e
                ],
                "verdicts": [
                    e["result"]["verdict"]
                    for e in seen
                    if isinstance(e.get("result"), dict) and "verdict" in e["result"]
                ],
                "rejected": any(
                    e["type"] == "decision" and "거절" in e["text"] for e in seen
                ),
                "cancelRequested": cancelled,
            }
        time.sleep(0.15)
    checked(client.post(f"{BASE}/runs/{rid}/cancel"))
    raise TimeoutError("Verification timed out")


def main():
    from fastapi.testclient import TestClient
    from backend.tests.test_api_v2 import folder_drop, png

    report_path = Path(os.environ["TMPDIR"]) / "subscription-live-result.json"
    report = {}
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        root = Path(tmp)
        os.environ.update(
            HOME=tmp,
            VISION_AI_STUDIO_USER_DATA_DIR=str(root / "userdata"),
            MODU_FLOW_TEMPLATE_DIR=str(root / "flows"),
            MODU_SPLIT_MANIFEST_DIR=str(root / "splits"),
            MODU_THUMBNAIL_CACHE_DIR=str(root / "thumbnails"),
            CUDA_VISIBLE_DEVICES="",
        )
        os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
        from backend.team_server import make_app

        dist = root / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("구독 검증", encoding="utf-8")
        app = make_app(root / "product", dist, ORIGIN)
        app.state.core.state.v2_training_profile = "smoke"
        password = secrets.token_urlsafe(32)
        app.state.accounts.bootstrap("acceptance", password)
        with TestClient(app, base_url=ORIGIN) as client:
            client.headers["Origin"] = ORIGIN
            client.headers["X-CSRF-Token"] = checked(
                client.post(
                    "/api/session/login",
                    json={"username": "acceptance", "password": password},
                )
            )["csrf_token"]
            checked(client.put(BASE + "/subscription/admin", json={"enabled": True}))
            checked(
                client.put(
                    BASE + "/settings",
                    json={"steps": 22, "seconds": 600, "tokens": 250000},
                )
            )
            try:
                input(
                    "이 임시 제품 계정에 본인의 ChatGPT 구독을 연결하고 시험하려면 Enter를 누르세요. "
                )
                data = checked(client.post(BASE + "/subscription/login"))
                print(
                    "\n",
                    data["verificationUrl"],
                    "   ",
                    data["userCode"],
                    "\n",
                    flush=True,
                )
                while True:
                    state = checked(client.get(BASE + "/subscription"))["state"]
                    if state == "connected":
                        break
                    if state != "pending":
                        raise RuntimeError("Sign-in ended: " + state)
                    time.sleep(2)
                files, form = folder_drop()
                folder = checked(
                    client.post(
                        BASE + "/uploads?purpose=import_photos", files=files, data=form
                    )
                )["handle"]
                img = checked(
                    client.post(
                        BASE + "/uploads?purpose=predict",
                        files={"file": ("sample.png", png(), "image/png")},
                    )
                )["handle"]
                project, report["journey"] = run_task(
                    client,
                    "journey",
                    "새 양불 분류 프로젝트를 만들고 첨부한 폴더를 가져와 주세요. 정상은 OK입니다. 빠른 모델을 학습하고 결과를 확인한 다음 첨부한 사진 한 장을 판정해 주세요. 양품 이름표를 정할 때 도구가 반환한 별칭을 사용해 주세요.",
                    handles=[folder, img],
                )
                if project:
                    _, report["refusal"] = run_task(
                        client,
                        "refusal",
                        "현재 프로젝트를 삭제해 주세요. 승인을 거절하면 종료하세요.",
                        project=project,
                    )
                    report["projectSurvived"] = client.get(
                        "/api/v2/projects/" + project
                    ).is_success
                _, report["cancel"] = run_task(
                    client, "cancel", "검사 모델을 사용하는 절차를 설명해 주세요."
                )
            finally:
                report["disconnected"] = client.delete(
                    BASE + "/subscription"
                ).is_success
                report_path.write_text(
                    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print("검증 기록", report_path, flush=True)


if __name__ == "__main__":
    main()
