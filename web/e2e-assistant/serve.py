"""Team server with the backend's fake assistant provider, for web/e2e-assistant (test code only).

Usage: serve.py --data DIR --dist DIR --port N --origin https://localhost:N --cert C --key K [--no-provider]

The fake provider is the backend's own FakeProvider (backend/assistant/provider.py), the same one backend tests
inject. Which scenario runs is chosen by markers in the user's message, so the browser test drives it with plain
sentences. Training uses the backend's smoke profile (64 px ResNet-18, no downloaded weights).
"""
import argparse
import json
import os
import sys
from pathlib import Path

PASSWORD = os.environ.get("MV_E2E_PASSWORD", "fixture-password-123")


def last(history, tool):
    for entry in reversed(history):
        if entry.get("tool") == tool:
            return entry["result"]
    return None


def handle_for(ctx, purpose):
    return next((h for h, p in ctx["handles"].items() if p == purpose), None)


def scenario(ctx):
    message, project, history = ctx["message"], ctx["project"], ctx["history"]
    scope = dict(project_id=project)
    answers = [h["answer"] for h in history if "answer" in h]
    if "연결 시험" in message:
        return "final", {"text": "확인"}
    if "[질문]" in message:
        if not answers:
            return "ask_user", {"text": "계속 진행하시겠습니까?"}
        return "final", {"text": "답변을 확인했습니다."}
    if "[호출]" in message:
        # The test names the one call itself: [호출] {"tool": ..., "args": {...}}
        call = json.loads(message.partition("[호출]")[2])
        if last(history, call["tool"]) is None:
            return call["tool"], call["args"]
        return "final", {"text": "요청하신 일을 마쳤습니다."}
    if "[기본 변경]" in message:
        if last(history, "set_access") is None:
            return "set_access", dict(scope, body={"mode": "team", "defaultRole": "inspector"})
        return "final", {"text": "기본 역할을 변경했습니다."}
    if "[예약 값 확인]" in message:
        return "reserve_import", dict(scope, body={"paths": [f"표면/{index:02}.png" for index in range(1, 36)]})
    if "[등록 위치 확인]" in message:
        return "import_labels_folder", dict(scope, body={"folder": "등록 대기", "format": "folders", "reviewed": False})
    if "[학습 값 확인]" in message:
        return "start_training", dict(scope, body={
            "advanced": {"inputSize": 256, "epochs": 8, "pretrained": False},
            "candidateBudget": 2, "speed": "precise",
        })
    if "[이름표 누락]" in message:
        return "patch_project", dict(scope, body={
            "name": "바꾸지 말아야 할 이름", "normalLabel": "없는 이름표",
        })
    if "[목표 변경]" in message:
        if last(history, "patch_project") is None:
            return "patch_project", dict(scope, body={"missRateTarget": 0.02})
        return "final", {"text": "놓친 불량 비율 목표를 변경했습니다."}
    if "[재검률 변경]" in message:
        report = last(history, "drift_report")
        if report is None:
            return "drift_report", dict(scope, days=1)
        if last(history, "drift_thresholds") is None:
            return "drift_thresholds", dict(scope, body={
                "revision": report["thresholds"]["revision"], "reviewRate": .001,
            })
        return "final", {"text": "재검률만 변경했습니다."}
    if "[설정 확인]" in message:
        if last(history, "patch_project") is None:
            return "patch_project", dict(scope, body={
                "name": "표면 검사", "targetReviewShare": 0.15,
            })
        return "final", {"text": "프로젝트 설정을 변경했습니다."}
    if "[공동 수정]" in message:
        photo = last(history, "list_photos")["items"][0]
        if not answers:
            return "ask_user", {"text": "선택한 사진의 이름표를 변경하시겠습니까?"}
        if last(history, "patch_photo") is None:
            return "patch_photo", dict(scope, photo_id=photo["id"], body={"label": "확인"})
        return "final", {"text": "사진의 이름표를 변경했습니다."}
    if "[분류 카드]" in message:
        if last(history, "patch_photo") is None:
            photo = last(history, "list_photos")["items"][0]
            return "patch_photo", dict(scope, photo_id=photo["id"], body={"label": "확인"})
        return "final", {"text": "사진의 이름표를 변경했습니다."}
    if "[미확인 수정]" in message:
        if last(history, "patch_photo") is None:
            return "patch_photo", dict(scope, photo_id=message.split()[-1], body={"label": "확인"})
        return "final", {"text": "사진의 이름표를 변경했습니다."}
    if "[사진 형식]" in message:
        handle = handle_for(ctx, "import_photos")
        if handle is None:
            return "request_files", {"purpose": "import_photos"}
        if last(history, "import_photos") is None:
            return "import_photos", dict(scope, handle=handle)
        return "final", {"text": "사진과 이름표에서 가져온 사진을 확인하십시오."}
    if "[여정]" in message:
        if not project:
            return "create_project", {"body": {"name": "도우미 검사"}}
        if handle_for(ctx, "import_photos") is None:
            # 사진을 미리 첨부하지 않았으면 실행 도중에 요청한다 (files 사건).
            return "request_files", {"purpose": "import_photos"}
        if last(history, "import_photos") is None:
            return "import_photos", dict(scope, handle=handle_for(ctx, "import_photos"))
        listed = last(history, "list_photos")
        if listed is None or "counts" not in listed or listed["counts"].get("total") != 16:
            return "list_photos", dict(scope, limit=1)
        if not answers:
            return "ask_user", {"text": "어떤 이름표가 정상(양품)입니까?"}
        if last(history, "patch_project") is None:
            return "patch_project", dict(scope, body={"normalLabel": answers[-1]})
        if last(history, "start_training") is None:
            return "start_training", dict(scope, body={"speed": "fast"})
        job = last(history, "get_job")
        if "model_results" not in {h.get("tool") for h in history}:
            return "model_results", dict(scope, model_id=job["modelId"])
        return "final", {"text": "모델을 만들고 검증 결과를 확인했습니다. 결과 화면에서 판정해 보십시오."}
    for word, purpose in (
        ("묶음", "inspect_uploaded"),
        ("맞춤", "crop"),
        ("이름표", "import_labels"),
        ("한장", "predict"),
    ):
        if "[" + word + "]" in message:
            if handle_for(ctx, purpose) is None:
                return "request_files", {"purpose": purpose}
            return "final", {"text": "첨부를 확인했습니다."}
    if "[기록 파일]" in message:
        record = last(history, "decisions")
        if record is None:
            return "decisions", dict(scope, format="csv", limit=2)
        assert record == {"downloadReady": True}
        return "final", {"text": "결정 기록의 조회 범위를 확인하십시오."}
    if "[사진 검사]" in message:
        purpose = "inspect_uploaded"
        if handle_for(ctx, purpose) is None:
            return "request_files", {"purpose": purpose}
        if last(history, purpose) is None:
            model = last(history, "get_project")["latestModelId"]
            return purpose, dict(scope, model_id=model, handle=handle_for(ctx, purpose), bundleId="오전 확인")
        return "final", {"text": "검사 기록에서 판정과 재검 수를 확인하십시오."}
    if "[이름표 미리보기]" in message:
        purpose = "import_labels"
        if handle_for(ctx, purpose) is None:
            return "request_files", {"purpose": purpose}
        options = dict(format="labelme", reviewed="[검토 완료]" in message)
        if last(history, purpose) is None:
            return purpose, dict(scope, options=options, handle=handle_for(ctx, purpose))
        if last(history, "import_staged_labels") is None:
            preview = last(history, purpose)["preview"]
            if "[변경]" in message:
                options["reviewed"] = True
            return "import_staged_labels", dict(scope, body={**options, "previewToken": preview["previewToken"]})
        return "final", {"text": "사진과 이름표에서 반영한 자료를 확인하십시오."}
    if "[사진 수]" in message:
        counts = last(history, "list_photos")["counts"]
        remaining = counts["total"] - counts["reviewed"]
        return "final", {"text": f"확인할 사진이 {remaining}장 남았습니다."}
    if "[프로젝트 목록]" in message:
        if last(history, "list_projects") is None:
            return "list_projects", {}
        return "final", {"text": "프로젝트 목록을 확인했습니다."}
    if "[판정]" in message:
        sample = handle_for(ctx, "predict")
        got = last(history, "get_project")
        if "predict" not in {h.get("tool") for h in history}:
            return "predict", dict(scope, model_id=got["latestModelId"], handle=sample)
        return "final", {"text": "새 사진의 판정을 마쳤습니다."}
    if "[사진 삭제]" in message:
        listed = last(history, "list_photos")
        if listed is None or len(listed.get("items", [])) < 2:
            return "list_photos", dict(scope, limit=3)
        done = [h for h in history if h.get("tool") == "delete_photos"]
        if not done:
            items = last(history, "list_photos")["items"][:2]
            return "delete_photos", dict(scope, body={"ids": [i["id"] for i in items]})
        return "final", {"text": "사진 2장을 삭제했습니다."}
    if "[프로젝트 삭제]" in message:
        if last(history, "delete_project") is None:
            return "delete_project", scope
        return "final", {"text": "프로젝트를 삭제했습니다."}
    if message.startswith("[가져오기 중지] "):
        if last(history, "cancel_job") is None:
            return "cancel_job", dict(scope, job_id=message.partition("] ")[2].split()[0])
        return "final", {"text": "작업을 마쳤습니다."}
    if "[긴 학습]" in message:
        if last(history, "start_training") is None:
            return "start_training", dict(scope, body={"speed": "precise"})
        return "final", {"text": "학습이 끝났거나 중지되었습니다."}
    return "final", {"text": "요청을 확인했습니다."}


def main():
    from backend.tests.steady_disk.sitecustomize import install

    install()
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--no-provider", action="store_true")
    args = parser.parse_args()
    data = args.data.resolve()
    for name, folder in [
        ("VISION_AI_STUDIO_USER_DATA_DIR", "state"),
        ("MODU_FLOW_TEMPLATE_DIR", "flows"),
        ("MODU_SPLIT_MANIFEST_DIR", "splits"),
        ("MODU_THUMBNAIL_CACHE_DIR", "thumbs"),
    ]:
        os.environ[name] = str(data / folder)
    os.environ.pop("MODU_ASSISTANT_OPENAI_API_KEY", None)
    # A site has a zone. Without one every administrator is told so on every page.
    os.environ.setdefault("MV_TIMEZONE", "Asia/Seoul")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from backend.assistant import provider as provider_module
    from backend.assistant.provider import FakeProvider
    from backend.team_server import make_app

    async def probe(self):
        # 연결 시험(POST /assistant/settings/test)도 외부로 나가지 않게 공급자의 응답을 대신한다.
        return "확인", 12

    if not args.no_provider:
        provider_module.OpenAIProvider.probe = probe

    app = make_app(data, args.dist, args.origin, "cpu")
    app.state.core.state.v2_training_profile = "smoke"
    accounts = app.state.accounts
    accounts.bootstrap("admin", PASSWORD)
    accounts.create_user("member", PASSWORD)
    if not args.no_provider:
        app.state.assistant.provider = FakeProvider(scenario)
    uvicorn.run(app, host="127.0.0.1", port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key, access_log=False)


if __name__ == "__main__":
    main()
