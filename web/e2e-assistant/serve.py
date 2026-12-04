"""Team server with the backend's fake assistant provider, for web/e2e-assistant (test code only).

Usage: serve.py --data DIR --dist DIR --port N --origin https://localhost:N --cert C --key K [--no-provider]

The fake provider is the backend's own FakeProvider (backend/assistant/provider.py), the same one backend tests
inject. Which scenario runs is chosen by markers in the user's message, so the browser test drives it with plain
sentences. Training uses the backend's smoke profile (64 px ResNet-18, no downloaded weights).
"""
import argparse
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
            return "ask_user", {"text": "계속 진행할까요?"}
        return "final", {"text": "답변을 확인했습니다."}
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
    if "[긴 학습]" in message:
        if last(history, "start_training") is None:
            return "start_training", dict(scope, body={"speed": "precise"})
        return "final", {"text": "학습이 끝났거나 중지되었습니다."}
    return "final", {"text": "요청을 확인했습니다."}


def main():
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
