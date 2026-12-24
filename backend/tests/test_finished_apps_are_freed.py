"""A finished test's application is freed, so a test process does not grow by one application per test."""
import gc
import weakref

from fastapi import FastAPI
from fastapi.testclient import TestClient


def finished_app():
    app = FastAPI()

    @app.get('/count')
    async def count():
        return len(app.routes)

    with TestClient(app) as client:
        assert client.get('/count').status_code == 200
    return weakref.ref(app)


def test_the_end_of_a_test_frees_its_application(request):
    app = finished_app()
    gc.collect()
    # FastAPI still holds it here. When this fails, FastAPI has changed and the hook in backend/conftest.py can go.
    assert app() is not None
    hooks = [plugin for plugin in request.config.pluginmanager.get_plugins()
             if (getattr(plugin, '__file__', None) or '').replace('\\', '/').endswith('/backend/conftest.py')]
    assert len(hooks) == 1
    hooks[0].pytest_runtest_logfinish()
    gc.collect()
    assert app() is None
