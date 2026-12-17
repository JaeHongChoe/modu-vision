import asyncio
import json

from backend.assistant.runtime import Runtime, TITLES
from backend.assistant.tool_help import AREAS, HELP, PROVIDER_NAMES
from backend.tests.test_api_v2 import server


def wire_size(tools):
    return len(json.dumps(tools, separators=(",", ":"), ensure_ascii=False).encode())


def test_tool_areas_reach_every_operation_and_reduce_wire_size(server, tmp_path):
    app, _ = server
    runtime = Runtime(app, tmp_path / "assistant")
    assert set(runtime.entries) == set(HELP) == set(TITLES)
    run = {"admin": True, "history": []}
    full = runtime.tools(run)
    full_size = wire_size(full)
    reached = set()
    sizes = {}
    for area in AREAS:
        assert asyncio.run(runtime.action(run, "select_tool_area", {"area": area})) == {"area": area}
        specs = runtime.tools(run, staged=True)
        if area == "training":
            saved = next(tool for tool in specs if tool["name"] == "missed_evaluation_photos")
            assert "metric=missed" in saved["description"] and "metric=wrong" in saved["description"]
            assert "model_evaluations" in saved["parameters"]["properties"]["evaluation_id"]["description"]
        sizes[area] = wire_size(specs)
        reached.update(tool["name"] for tool in specs)
    assert {PROVIDER_NAMES.get(name, name) for name in runtime.entries} <= reached
    assert max(sizes.values()) < full_size / 2
    run.update(admin=False, tool_area="administration")
    assert "set_gpu_settings" not in {tool["name"] for tool in runtime.tools(run, staged=True)}
    assert "set_gpu_settings" not in json.dumps(runtime.tools(run, staged=True))
    print(f"Assistant catalogue UTF-8 bytes: full={full_size}, staged={sizes}")
