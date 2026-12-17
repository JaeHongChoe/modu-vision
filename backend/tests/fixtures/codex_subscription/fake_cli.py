"""Local JSON-RPC subprocess fixture. Its only credentials are synthetic actor labels."""

import json
import os
from pathlib import Path
import socket
import sys
import time

home = Path(os.environ["CODEX_HOME"])


def send(**data):
    print(json.dumps(data), flush=True)


def notify(method, **params):
    send(method=method, params=params)


for line in sys.stdin:
    req = json.loads(line)
    method = req["method"]
    if "id" not in req:
        continue
    n = req["id"]
    if method == "account/login/start":
        send(
            id=n,
            result={
                "type": "chatgptDeviceCode",
                "loginId": "LOGIN",
                "userCode": "TEST-CODE",
                "verificationUrl": "https://auth.openai.com/codex/device",
            },
        )
        (home / "auth.json").write_text(home.parent.name, encoding="utf-8")
        notify("account/login/completed", loginId="LOGIN", success=True)
    elif method == "account/read":
        identity = (home / "auth.json").read_text(encoding="utf-8")
        send(
            id=n,
            result={
                "account": {"type": "chatgpt", "email": identity + "@example.invalid"}
            },
        )
    elif method == "account/rateLimits/read":
        send(id=n, result={"rateLimits": {"primary": {"usedPercent": 5}}})
    elif method == "thread/start":
        send(id=n, result={"thread": {"id": "thread"}})
    elif method == "turn/start":
        ctx = json.loads(req["params"]["input"][0]["text"])
        send(id=n, result={"turn": {"id": "turn"}})
        if ctx["message"] == "wait":
            prepared = home / "child.pid.tmp"
            prepared.write_text(str(os.getpid()), encoding="ascii")
            prepared.replace(home / "child.pid")
            time.sleep(100)
        else:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.connect(os.environ["TEST_SOCKET"])
                sock.sendall(os.environ["TEST_TOKEN"].encode() + b"\n")
                io = sock.makefile("rb")
                if ctx["message"] == "over":
                    notify(
                        "thread/tokenUsage/updated",
                        threadId="thread",
                        turnId="turn",
                        tokenUsage={"total": {"totalTokens": 25}},
                    )
                    time.sleep(0.15)
                for i in range(1 if ctx["message"] == "remove" else 2):
                    req = {
                        "id": i,
                        "method": "tools/call",
                        "params": {"name": "list_projects", "arguments": {}},
                    }
                    if ctx["message"] == "remove":
                        req["params"] = {
                            "name": "delete_project",
                            "arguments": {"project_id": ctx["project"]},
                        }
                    if not i and ctx["message"].startswith("question-"):
                        text = {
                            "question-limit": "가" * 3999 + "🟡",
                            "question-long": "가" * 4000 + "설정을 변경하지 말까요?",
                            "question-invalid": [],
                            "question-arguments": None,
                            "question-empty": "\u3164\u2800",
                            "question-false": "설정을 저장했습니다. 다음 작업을 계속할까요?",
                        }[ctx["message"]]
                        req["params"] = {"name": "ask_user", "arguments": {"text": text} if text is not None else []}
                    sock.sendall(json.dumps(req).encode() + b"\n")
                    if not io.readline():
                        break
            if ctx["message"] != "usage-missing":
                notify(
                    "thread/tokenUsage/updated",
                    threadId="thread",
                    turnId="turn",
                    tokenUsage={"total": {"totalTokens": 0 if ctx["message"] == "usage-zero" else 25}},
                )
            notify(
                "item/completed",
                threadId="thread",
                turnId="turn",
                item={"type": "agentMessage", "text": identity + "@example.invalid"},
            )
            notify(
                "turn/completed",
                threadId="thread",
                turn={"id": "turn", "status": "completed"},
            )
    else:
        send(id=n, result={})
