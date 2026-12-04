"""Inspect the actual request from pinned Codex against an offline model stub."""

import json
import os
from pathlib import Path
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ,
    reason="requires two development Codex installs",
)
@pytest.mark.parametrize(
    "case", ["old", "same_config", "image_off", "stock_model", "restricted_model"]
)
def test_offline_model_tool_inventory(tmp_path, case):
    inventory = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            inventory.extend(
                tool.get("name", tool["type"]) for tool in request.get("tools", [])
            )
            self.send_response(400)
            self.end_headers()

    tools = Path(os.environ["MV_DEV"]) / "tools"
    install = Path(os.environ["MV_CODEX_PROBE_INSTALL"])
    if case == "old":
        install = tools / "assistant-codex-0.130.0"
    cli = install / "node_modules/@openai/codex/bin/codex.js"
    disabled = (
        "shell_tool unified_exec plugins hooks apps multi_agent computer_use browser_use "
        "browser_use_external in_app_browser image_generation tool_search tool_suggest "
        "workspace_dependencies skill_mcp_dependency_install"
    ).split()
    if case in {"image_off", "stock_model", "restricted_model"}:
        disabled.append("view_image")
    catalog = None
    if case in {"stock_model", "restricted_model"}:
        catalog = str(
            install / ("models-stock.json" if case == "stock_model" else "models.json")
        )
    with HTTPServer(("127.0.0.1", 0), Model) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            run = subprocess.run(
                [
                    str(tools / "node/bin/node"),
                    str(cli),
                    *(arg for feature in disabled for arg in ("--disable", feature)),
                    *(
                        ["-c", f"model_catalog_json={json.dumps(catalog)}"]
                        if catalog
                        else []
                    ),
                    "-c",
                    'model_provider="probe"',
                    "-c",
                    'model_providers.probe.name="probe"',
                    "-c",
                    f'model_providers.probe.base_url="http://127.0.0.1:{server.server_port}/v1"',
                    "-c",
                    'model_providers.probe.wire_api="responses"',
                    "-c",
                    'web_search="disabled"',
                    "-c",
                    "tools.view_image=false",
                    "-c",
                    "experimental_use_freeform_apply_patch=false",
                    "exec",
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "--sandbox",
                    "read-only",
                    "-m",
                    "gpt-5.5" if catalog else "gpt-5.4",
                    "Return OK.",
                ],
                cwd=tmp_path,
                env={
                    "HOME": str(tmp_path),
                    "CODEX_HOME": str(tmp_path),
                    "PATH": str(tools / "node/bin"),
                },
                capture_output=True,
                timeout=35,
            )
        finally:
            server.shutdown()
            thread.join()
    assert inventory, run.stderr.decode(errors="replace")[-2000:]
    print("Effective tools:", sorted(inventory))
    if case == "old":
        expected = {"apply_patch", "request_user_input", "update_plan", "view_image"}
    else:
        expected = {"create_goal", "get_goal", "update_goal", "request_user_input"}
        if case == "same_config":
            expected.add("view_image")
        if case == "stock_model":
            expected.add("apply_patch")
    assert sorted(inventory) == sorted(expected)
