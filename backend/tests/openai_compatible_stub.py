"""A minimal OpenAI-compatible model server for tests (Chat Completions on loopback only).

Usage: python -m backend.tests.openai_compatible_stub --port N [--key K] [--log FILE]
       [--cert C --keyfile K]

Models (GET /v1/models):
  stub-tools     calls tools: report_status for the connection test, then list_projects once,
                 then answers in text.
  stub-notools   refuses any request that carries tools (as vLLM does without a tool parser)
                 and answers plain requests in text.
  stub-texttool  prints a tool call as text instead of returning tool_calls.

Every request is appended to --log as one JSON line (path, model, whether the key matched,
tool names, request size, and whether the body contained image data or the word 'png'), so tests
can check what reached the model server. It never contacts anything else.
"""

import argparse
import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ("stub-tools", "stub-notools", "stub-texttool")


def completion(model, message, tokens=12):
    return {
        "id": "chatcmpl-stub",
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": tokens - 2, "completion_tokens": 2, "total_tokens": tokens},
    }


def call(name, arguments):
    return {"content": None, "tool_calls": [{
        "id": "call_stub", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


def answer(body):
    model = body.get("model")
    tools = [t["function"]["name"] for t in body.get("tools") or []]
    messages = body.get("messages") or []
    user = next((m.get("content") or "" for m in reversed(messages) if m.get("role") == "user"), "")
    if model not in MODELS:
        return 404, {"error": {"message": f"The model `{model}` does not exist.", "code": "model_not_found"}}
    if model == "stub-notools" and not tools:
        if "[근거 없는 완료]" in user:
            return 200, completion(model, {"content": "사진 두 장을 삭제했습니다."})
        if "[응답 줄바꿈]" in user:
            return 200, completion(model, {"content": "검사 결과\n확인할 사진이 8장입니다.\n전체 18장 · 재검 8장"})
        if "[설명 말투]" in user:
            return 200, completion(model, {"content": "새 검사에서 프로젝트를 만들면 돼요."})
    if model == "stub-tools" and tools:
        if "[토큰 추정]" in user and '"tool": "list_projects"' not in user:
            response = completion(model, call("list_projects", {}))
            del response["usage"]
            return 200, response
        if "[토큰 추정]" in user:
            return 200, completion(model, {"content": "프로젝트 목록을 확인했습니다."}, 41)
        if "[실행 없는 질문]" in user:
            return 200, completion(model, call("ask_user", {"text": "자동 합격을 허용했습니다. 다음 검사도 실행하시겠습니까?"}))
        if "[형식 없는 질문]" in user:
            return 200, completion(model, call("ask_user", {"text": {"label": "분류"}}))
        if "[빈 질문]" in user:
            return 200, completion(model, call("ask_user", {"text": "   "}))
        if "[잘못된 마무리]" in user:
            return 200, completion(model, call("final", {"text": ["실행했습니다."]}))
        if "[실행 없는 변경]" in user:
            return 200, completion(model, {"content": "자동 합격을 허용했습니다."})
        if "[질문 말투]" in user and '"answer"' not in user:
            return 200, completion(model, call("ask_user", {"text": "계속 진행할까요?"}))
        if "[질문 말투]" in user:
            return 200, completion(model, {"content": "답변을 받았습니다."})
    if model == "stub-notools":
        if tools:
            return 400, {"error": {"message": '"auto" tool choice requires --enable-auto-tool-choice and '
                                              "--tool-call-parser to be set", "type": "BadRequestError"}}
        if "[요청하지 않은 호출]" in user:
            return 200, completion(model, call("list_projects", {}))
        return 200, completion(model, {"content": "OK" if user == "Reply OK." else
                                       "도구를 쓸 수 없는 연결입니다. 프로젝트 목록은 시작 화면에서 확인하십시오."})
    if model == "stub-texttool":
        if tools:
            return 200, completion(model, {"content": '<tool_call>{"name": "list_projects", "arguments": {}}</tool_call>'})
        return 200, completion(model, {"content": "OK"})
    if not tools:
        return 200, completion(model, {"content": "OK"})
    if "report_status" in tools:
        return 200, completion(model, call("report_status", {"status": "ok"}))
    try:
        context = json.loads(user)
    except ValueError:
        context = {}
    history = context.get("history") or []
    listed = next((h["result"] for h in history if h.get("tool") == "list_projects"), None)
    if listed is None and "list_projects" in tools:
        return 200, completion(model, call("list_projects", {}), 40)
    count = len(listed.get("items", [])) if isinstance(listed, dict) else 0
    return 200, completion(model, {"content": f"<think>목록을 셉니다.</think>사내 모델이 프로젝트 {count}개를 확인했습니다."}, 40)


def serve(port, key=None, log=None, cert=None, keyfile=None):
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def record(self, raw, body):
            if not log:
                return
            text = raw.decode("utf-8", "replace")
            row = dict(
                path=self.path, method=self.command, model=body.get("model"),
                authorized=self.headers.get("Authorization") == f"Bearer {key}" if key else None,
                host=self.headers.get("Host"),
                tools=[t["function"]["name"] for t in body.get("tools") or []],
                bytes=len(raw),
                imageData=bool(re.search(r"data:image|iVBORw0KGgo|/9j/", text)),
            )
            with lock, open(log, "a", encoding="utf-8") as out:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")

        def authorized(self):
            return not key or self.headers.get("Authorization") == f"Bearer {key}"

        def do_GET(self):
            self.record(b"", {})
            if not self.authorized():
                return self.reply(401, {"error": {"message": "invalid key"}})
            if self.path.rstrip("/") == "/v1/models":
                return self.reply(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in MODELS]})
            self.reply(404, {"error": {"message": "not found"}})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = {}
            self.record(raw, body)
            if not self.authorized():
                return self.reply(401, {"error": {"message": "invalid key"}})
            if self.path.rstrip("/") != "/v1/chat/completions":
                return self.reply(404, {"error": {"message": "not found"}})
            self.reply(*answer(body))

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    if cert:
        import ssl

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, keyfile)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--key")
    parser.add_argument("--log")
    parser.add_argument("--cert")
    parser.add_argument("--keyfile")
    parser.add_argument("--closed-port", type=int)
    args = parser.parse_args()
    with serve(args.port, args.key, args.log, args.cert, args.keyfile) as server, socket.socket() as reserved:
        if args.closed_port is not None:
            # Bind without listening. Other processes cannot receive the failed probe.
            reserved.bind((server.server_address[0], args.closed_port))
        server.serve_forever()


if __name__ == "__main__":
    main()
