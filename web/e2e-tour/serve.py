"""The real team server (backend.team_server serve) for the screen tour, with two changes. When MV_TOUR_ASSISTANT=1 the
assistant answers from the backend's own fake provider, so that nothing is sent to an outside host. The models of
fixture projects (fixed ids) count as ready. Test code only.

  python web/e2e-tour/serve.py serve --data DIR --port N --origin https://localhost:N --cert C --key K
"""
import importlib.util
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def module_at(name, path):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scenario():
    return module_at("tour_scenario", "web/e2e-assistant/serve.py").scenario


def main():
    from backend import team_server

    make = team_server.make_app

    def with_test_provider(*args, **kwargs):
        from backend.assistant import provider

        async def probe(self):
            return "확인", 12

        provider.OpenAIProvider.probe = probe
        app = make(*args, **kwargs)
        app.state.assistant.provider = provider.FakeProvider(scenario())
        return app

    # The projects that a fixture writes have no trained engine; readiness alone is substituted, for their models only.
    fixture = module_at("tour_evaluation", "web/e2e-http/evaluation_fixture.py")
    fixture.allow_saved_model()
    if os.environ.get("MV_TOUR_ASSISTANT") == "1":
        team_server.make_app = with_test_provider
    team_server.main()


if __name__ == "__main__":
    main()
