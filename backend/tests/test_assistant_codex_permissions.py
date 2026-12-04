"""Exercise the supported v0.172 image permission profile using generated pixels."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
from threading import Thread

import pytest
from PIL import Image


@pytest.mark.skipif(
    "MV_CODEX_PROBE_INSTALL" not in os.environ, reason="requires throwaway Codex 0.172"
)
@pytest.mark.parametrize("inside", [True, False], ids=["scratch", "outside"])
def test_image_permission_profile(tmp_path, inside):
    home, scratch = tmp_path / "home", tmp_path / "scratch"
    home.mkdir()
    scratch.mkdir()
    marker = (scratch if inside else home) / "sample.png"
    Image.new("RGB", (2, 2), "green").save(marker)
    (home / "config.toml").write_text(
        'default_permissions="test"\n[permissions.test.filesystem]\n'
        '":minimal"="read"\n":workspace_roots"="read"\n'
        f'{json.dumps(str(home))}="deny"\n',
        encoding="utf-8",
    )
    observed = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            output = [
                v for v in data["input"] if v.get("type") == "function_call_output"
            ]
            if output:
                observed.extend(v["output"] for v in output)
            item = dict(
                type="function_call",
                name="view_image",
                call_id="fixture",
                arguments=json.dumps({"path": str(marker)}),
            )
            events = [{"type": "response.created", "response": {"id": "fixture"}}]
            if not output:
                assert any(t.get("name") == "view_image" for t in data["tools"])
                events.append({"type": "response.output_item.done", "item": item})
            events.append({"type": "response.completed", "response": {"id": "fixture"}})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())

    with HTTPServer(("127.0.0.1", 0), Model) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        tool_dir = Path(os.environ["MV_DEV"]) / "tools/node/bin"
        cli = (
            Path(os.environ["MV_CODEX_PROBE_INSTALL"])
            / "node_modules/@openai/codex/bin/codex.js"
        )
        try:
            run = subprocess.run(
                [
                    str(tool_dir / "node"),
                    str(cli),
                    "--enable",
                    "view_image",
                    "-c",
                    'model_provider="fixture"',
                    "-c",
                    'model_providers.fixture.name="fixture"',
                    "-c",
                    f'model_providers.fixture.base_url="http://127.0.0.1:{server.server_port}/v1"',
                    "exec",
                    "--skip-git-repo-check",
                    "--ephemeral",
                    "-m",
                    "gpt-5.4",
                    "Check fixture.",
                ],
                cwd=scratch,
                env={"HOME": str(home), "CODEX_HOME": str(home), "PATH": str(tool_dir)},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=25,
            )
        finally:
            server.shutdown()
            thread.join()
    assert observed, run.stderr.decode(errors="replace")[-1200:]
    result = json.dumps(observed)
    if inside:
        assert "input_image" in result, result[:400]
    else:
        assert "input_image" not in result
        assert "unable to locate image" in result or "unable to read image" in result, (
            result[:400]
        )
