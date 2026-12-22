"""A request that only reads never repairs or rewrites the settings of the project it names.

Loading a project also migrates old manifests, restores a missing label set registry and corrects moved paths. That
belongs to starting the service, opening a project and changing it. A GET or HEAD request uses the same loader and
gets the same answer, without any of those writes."""

from contextvars import ContextVar

_reading = ContextVar("reading_request", default=False)


def reading():
    return _reading.get()


class ReadRequestMiddleware:
    """Pure ASGI, so that the mark reaches the project middleware, the routes and their worker threads."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in ("GET", "HEAD"):
            return await self.app(scope, receive, send)
        token = _reading.set(True)
        try:
            await self.app(scope, receive, send)
        finally:
            _reading.reset(token)
