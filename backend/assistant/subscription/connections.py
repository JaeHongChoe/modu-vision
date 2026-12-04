import asyncio
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit

from fastapi import HTTPException

from ..subscription_sandbox import credential_home
from .provider import SubscriptionProvider
from .qualification import qualified
from .subscription_config import config
from .subscription_rpc import session, Unavailable


class Connections:
    def __init__(self, runtime):
        self.runtime = runtime
        self.tools = (
            Path(os.environ["MV_DEV"]) / "tools" if os.environ.get("MV_DEV") else None
        )
        self.pending = {}
        self.states = {}
        self.lock = asyncio.Lock()
        self.verify = qualified
        with runtime.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS subscription_settings(id INTEGER PRIMARY KEY, enabled INTEGER);
                CREATE TABLE IF NOT EXISTS subscription_accounts(actor TEXT PRIMARY KEY, email TEXT NOT NULL);
            """)

    def open(self, home, cfg, handler=None):
        return session(self.tools, home, cfg, handler, online=True)

    def enabled(self):
        with self.runtime.db() as db:
            row = db.execute(
                "SELECT enabled FROM subscription_settings WHERE id=1"
            ).fetchone()
        return bool(row and row[0] and self.verify(self.tools))

    def home(self, actor):
        return credential_home(self.runtime.folder, actor)

    def account(self, actor):
        with self.runtime.db() as db:
            row = db.execute(
                "SELECT email FROM subscription_accounts WHERE actor=?", (actor,)
            ).fetchone()
        return row[0] if row and (self.home(actor) / "auth.json").is_file() else None

    def status(self, actor):
        account = self.account(actor)
        return {
            "experimental": True,
            "enabled": self.enabled(),
            "state": "connected" if account else self.states.get(actor, "disconnected"),
            "account": account,
        }

    def select(self, actor):
        if not self.account(actor) or not self.enabled():
            return None
        if self.lock.locked() or any(
            run["actor"] == actor and getattr(run["provider"], "subscription", False)
            for run in self.runtime.tasks.values()
        ):
            raise HTTPException(409, "현재 연결 작업이 끝난 후 다시 시도하십시오.")
        return SubscriptionProvider(self, actor, self.home(actor))

    async def stop(self, actor):
        tasks = [
            task for key, task in self.pending.items() if actor is None or key == actor
        ]
        tasks += [
            r["task"]
            for r in self.runtime.tasks.values()
            if (actor is None or r["actor"] == actor)
            and getattr(r["provider"], "subscription", False)
        ]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def disconnect(self, actor):
        async with self.lock:
            await self.stop(actor)
            home = self.home(actor)
            shutil.rmtree(home)
            self.states.pop(actor, None)
            with self.runtime.db() as db:
                db.execute("DELETE FROM subscription_accounts WHERE actor=?", (actor,))
                db.commit()

    async def configure(self, enabled):
        async with self.lock:
            if enabled and not self.verify(self.tools):
                raise HTTPException(503, "도구 및 자격 증명 격리 검증이 필요합니다.")
            with self.runtime.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO subscription_settings VALUES(1,?)",
                    (enabled,),
                )
                db.commit()
            if not enabled:
                await self.stop(None)
        return {"enabled": enabled, "experimental": True}

    async def start(self, actor):
        async with self.lock:
            if not self.enabled():
                raise HTTPException(409, "개인 구독 연결이 꺼져 있습니다.")
            if actor in self.pending or self.account(actor):
                raise HTTPException(409, "이미 연결 중이거나 연결된 계정입니다.")
            ready = asyncio.get_running_loop().create_future()
            self.states[actor] = "pending"
            self.pending[actor] = asyncio.create_task(self.login(actor, ready))
        return await asyncio.shield(ready)

    async def login(self, actor, ready):
        try:
            home = self.home(actor)
            with tempfile.TemporaryDirectory(dir=home) as tmp:
                async with (
                    asyncio.timeout(900),
                    self.open(Path(tmp), config()) as client,
                ):
                    data = await client.request(
                        "account/login/start", {"type": "chatgptDeviceCode"}
                    )
                    url = urlsplit(data["verificationUrl"])
                    if (
                        url.scheme != "https"
                        or url.netloc not in {"auth.openai.com", "chatgpt.com"}
                        or not re.fullmatch(r"[A-Za-z0-9 -]{4,32}", data["userCode"])
                    ):
                        raise Unavailable()
                    ready.set_result(
                        {"verificationUrl": url.geturl(), "userCode": data["userCode"]}
                    )
                    while True:
                        method, body = await client.events.get()
                        if method in {"error", "closed"}:
                            raise Unavailable()
                        if (
                            method == "account/login/completed"
                            and body.get("loginId") == data["loginId"]
                        ):
                            if not body.get("success"):
                                raise Unavailable()
                            break
                    account = (
                        await client.request("account/read", {"refreshToken": False})
                    )["account"]
                    if account["type"] != "chatgpt" or not isinstance(
                        account["email"], str
                    ):
                        raise Unavailable()
                src = Path(tmp) / "auth.json"
                if src.is_symlink() or not src.is_file():
                    raise Unavailable()
                src.chmod(0o600)
                os.replace(src, home / "auth.json")
                with self.runtime.db() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO subscription_accounts VALUES(?,?)",
                        (actor, account["email"]),
                    )
                    db.commit()
                self.states.pop(actor, None)
        except TimeoutError:
            self.states[actor] = "expired"
        except asyncio.CancelledError:
            self.states.pop(actor, None)
            raise
        except Exception:
            self.states[actor] = "failed"
        finally:
            self.pending.pop(actor, None)
            if not ready.done():
                ready.set_exception(HTTPException(503, "로그인을 시작할 수 없습니다."))
