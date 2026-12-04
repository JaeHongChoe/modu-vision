import asyncio
import os
from pathlib import Path

import pytest

from backend.assistant.subscription.subscription_launch import launch


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ, reason="requires development server"
)
def test_namespace_protocol(tmp_path):
    async def check():
        tools = Path(os.environ["MV_DEV"]) / "tools"
        async with launch(tools, tmp_path, "", "--version") as proc:
            output, _ = await asyncio.wait_for(proc.communicate(), 10)
            assert output.strip() == b"codex-cli 0.172.0"

    asyncio.run(check())


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ, reason="requires development server"
)
def test_isolated_account_status(tmp_path):
    from backend.assistant.subscription.subscription_rpc import session

    async def check():
        async with session(
            Path(os.environ["MV_DEV"]) / "tools", tmp_path, ""
        ) as client:
            result = await client.request("account/read", {"refreshToken": False})
            assert result["account"] is None

    asyncio.run(check())


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ, reason="requires development server"
)
@pytest.mark.parametrize(
    "mode,saved,persists",
    [
        ("file", True, True),
        ("keyring", False, False),
        ("ephemeral", True, False),
    ],
)
def test_storage_without_bus_or_network(tmp_path, mode, saved, persists):
    async def check():
        tools = Path(os.environ["MV_DEV"]) / "tools"
        cfg = f'cli_auth_credentials_store="{mode}"\n'
        async with launch(tools, tmp_path, cfg, "login", "--with-api-key") as child:
            await asyncio.wait_for(child.communicate(b"synthetic-fixture\n"), 10)
            assert (child.returncode == 0) == saved
        assert (tmp_path / "auth.json").is_file() == persists
        async with launch(tools, tmp_path, cfg, "login", "status") as child:
            await asyncio.wait_for(child.communicate(), 10)
            assert (child.returncode == 0) == persists

    asyncio.run(check())
