"""Per-process mount, PID and network namespaces with fixed TLS destinations."""

import asyncio
import os
import shutil
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
import tempfile


@asynccontextmanager
async def launch(
    installation,
    home,
    config,
    *args,
    mcp_handler=None,
    model_fixture=None,
    online=False,
):
    tools = Path(installation)
    package = (
        tools / "assistant-codex-0.172.0"
        if online
        else Path(os.environ["MV_CODEX_PROBE_INSTALL"])
    )
    cli = "/package/node_modules/@openai/codex/bin/codex.js"
    vendor = (
        package
        / "node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl"
    )
    async with AsyncExitStack() as stack:
        # Bind using a directory FD to accommodate long product data paths.
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=home.parent)))
        process_home = home
        if online:
            process_home = tmp / "codex"
            process_home.mkdir(mode=0o700)
            auth_file = home / "auth.json"
            if auth_file.is_symlink():
                raise PermissionError("자격 증명 파일 형식이 잘못되었습니다.")
            if auth_file.exists():
                shutil.copyfile(auth_file, process_home / "auth.json")
                (process_home / "auth.json").chmod(0o600)
        directory_fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, directory_fd)
        bind_dir = Path(f"/proc/self/fd/{directory_fd}")
        connections = set()

        def track(callback):
            def accept(reader, writer):
                task = asyncio.create_task(callback(reader, writer))
                connections.add(task)
                task.add_done_callback(connections.discard)

            return accept

        async def cleanup():
            for task in list(connections):
                task.cancel()
            await asyncio.gather(*connections, return_exceptions=True)

        stack.push_async_callback(cleanup)

        mounts = []
        if online:
            from .subscription_bridge import ENDPOINTS, forward

            hosts = tmp / "hosts"
            hosts.write_text(
                "127.0.0.1 localhost\n"
                + "".join(f"{ip} {name}\n" for name, ip in ENDPOINTS.items()),
                encoding="ascii",
            )
            mounts.extend(["--ro-bind", str(hosts), "/etc/hosts"])
            for idx, domain in enumerate(ENDPOINTS):

                async def accept(reader, writer, domain=domain):
                    await forward(
                        (reader, writer), asyncio.open_connection(domain, 443)
                    )

                server = await asyncio.start_unix_server(
                    track(accept), path=bind_dir / str(idx)
                )
                await stack.enter_async_context(server)
                mounts.extend(["--ro-bind", str(tmp / str(idx)), "/bridge/" + domain])
        if model_fixture:
            mounts.extend(["--ro-bind", str(model_fixture), "/bridge/fixture"])
        if mcp_handler:
            server = await asyncio.start_unix_server(
                track(mcp_handler), path=bind_dir / "m"
            )
            await stack.enter_async_context(server)
            mounts.extend(["--ro-bind", str(tmp / "m"), "/bridge/tools"])
        cfg = tmp / "config"
        cfg.write_text(config, encoding="utf-8")
        scriptdir = Path(__file__).resolve().parent
        for src, dst in [
            (package, "/package"),
            (tools / "node/bin/node", "/bin/node"),
            ("/usr/bin/python3.10", "/usr/bin/python3.10"),
            ("/usr/lib/python3.10", "/usr/lib/python3.10"),
            ("/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu"),
            ("/lib64", "/lib64"),
            ("/etc/ssl/certs", "/etc/ssl/certs"),
            (cfg, "/connection/config.toml"),
            (scriptdir / "subscription_bridge.py", "/bin/bridge.py"),
        ]:
            mounts.extend(["--ro-bind", str(src), dst])
        if mcp_handler:
            mounts.extend(
                ["--ro-bind", str(scriptdir / "subscription_mcp.py"), "/bin/mcp.py"]
            )
        cmd = [
            str(vendor / "codex-resources/bwrap"),
            "--unshare-all",
            *(
                ["--uid", "0", "--gid", "0", "--cap-add", "CAP_NET_BIND_SERVICE"]
                if online
                else []
            ),
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/scratch",
            "--chdir",
            "/scratch",
            "--bind",
            str(process_home),
            "/connection",
            *mounts,
            "--setenv",
            "PATH",
            "/bin",
            "--setenv",
            "HOME",
            "/scratch",
            "--setenv",
            "CODEX_HOME",
            "/connection",
            "--",
            "/usr/bin/python3.10",
            "-I",
            "-S",
            "/bin/bridge.py",
            "/bin/node",
            cli,
            *args,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            umask=0o077,
            limit=2**21,
        )
        try:
            yield proc
        finally:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()
            if online:
                refreshed = process_home / "auth.json"
                if refreshed.is_file() and not refreshed.is_symlink():
                    refreshed.chmod(0o600)
                    os.replace(refreshed, home / "auth.json")
