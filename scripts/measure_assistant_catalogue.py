"""Measure JSON tool definitions with the GPT-4.1 tokenizer."""

import json
import os
from pathlib import Path

from generate_api_types import main


def generate():
    import tiktoken

    from backend.assistant.runtime import Runtime
    from backend.assistant.tool_help import AREAS
    from backend.main import create_app

    data = Path(os.environ["VISION_AI_STUDIO_USER_DATA_DIR"])
    runtime = Runtime(create_app(str(data / "projects")), data / "assistant")
    encoding = tiktoken.encoding_for_model("gpt-4.1-mini")

    def size(tools):
        text = json.dumps(tools, separators=(",", ":"), ensure_ascii=False)
        return dict(bytes=len(text.encode()), tokens=len(encoding.encode_ordinary(text)))

    run = {"admin": True}
    sizes = {"complete": size(runtime.tools(run))}
    for area in AREAS:
        run["tool_area"] = area
        sizes[area] = size(runtime.tools(run, staged=True))
    return json.dumps(sizes, indent=2) + "\n"


if __name__ == "__main__":
    raise SystemExit(main(
        output_path=Path(os.environ.get("TMPDIR", ".")) / "assistant-tool-sizes.json",
        render=generate,
        script="measure_assistant_catalogue.py",
    ))
