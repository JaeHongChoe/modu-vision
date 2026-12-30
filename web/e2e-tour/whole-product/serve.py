"""The tour's team server: the shipped application with the product's own training profile.

Usage: serve.py --data DIR --dist DIR --port N --cert C --key K [--assistant]
``--assistant`` puts the stand-in provider of web/e2e-assistant in place, so nothing leaves this machine.
"""
import argparse
import importlib.util
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser()
    for name in ("data", "dist", "cert", "key"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--assistant", action="store_true")
    args = parser.parse_args()
    data = args.data.resolve()
    for name, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
        os.environ[name] = str(data / folder)
    os.environ.pop("MODU_ASSISTANT_OPENAI_API_KEY", None)
    sys.path.insert(0, str(REPO))
    import uvicorn
    from backend.assistant import provider
    from backend.team_server import make_app

    async def probe(self):
        return "확인", 12

    provider.OpenAIProvider.probe = probe
    app = make_app(data, args.dist, f"https://localhost:{args.port}", "cpu")
    if args.assistant:
        spec = importlib.util.spec_from_file_location("walk_provider", REPO / "web/e2e-assistant/serve.py")
        scenarios = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scenarios)
        app.state.assistant.provider = provider.FakeProvider(scenarios.scenario)
    uvicorn.run(app, host="127.0.0.1", port=args.port, ssl_certfile=str(args.cert), ssl_keyfile=str(args.key),
                access_log=False)


if __name__ == "__main__":
    main()
