"""Line photos the server cannot judge. A request with a valid line key that can be found again, by its part number or by
its request key, always leaves a record, so a photo that is missing, broken or of a kind the server does not take becomes a
recorded re-check with a fixed reason (``line_inference.infer``). A request that names neither stays a plain refusal:
nobody could find its part, and the installation check of a line computer sends an empty one on purpose.

Two places refuse a body before the handler sees it: the team server's size and time limit, and the form parser. Both
hand the request on with an empty photo instead (``without_photo``), and the handler says why (``line_refused``)."""
import io
import re

import anyio
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from PIL import Image
from starlette.exceptions import HTTPException

from . import line_answers
from .errors import ApiV2Error
from .original_input import require_original

_FORM = (b'--no-photo\r\nContent-Disposition: form-data; name="file"; filename="photo"\r\n'
         b"Content-Type: application/octet-stream\r\n\r\n\r\n--no-photo--\r\n")


REQUEST_KEY = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def can_be_found(part_id, request_key):
    """Does the record of this request lead back to the part, by its number or by the key the device kept?"""
    return bool(part_id or (request_key is not None and REQUEST_KEY.fullmatch(request_key)))


def leaves_record(request):
    """A photo request of an accepted line key whose record can be found again."""
    return bool(getattr(request.state, "line_key_id", None) and request.url.path.endswith("/infer")
                and can_be_found(request.query_params.get("partId"), request.headers.get("idempotency-key")))


def without_photo(scope):
    """The same request with an empty photo: ``(scope, receive)``."""
    headers = [(name, value) for name, value in scope["headers"]
               if name.lower() not in (b"content-type", b"content-length", b"transfer-encoding")]
    headers += [(b"content-type", b"multipart/form-data; boundary=no-photo"),
                (b"content-length", str(len(_FORM)).encode())]

    async def receive():
        return {"type": "http.request", "body": _FORM, "more_body": False}

    return {**scope, "headers": headers}, receive


class LineRoute(APIRoute):
    """A line request whose form holds no photo field, or is no form, reaches the handler with an empty photo."""

    def get_route_handler(self):
        handle = super().get_route_handler()
        if self.name != "infer":
            return handle

        async def answered(request):
            try:
                response = await handle(request)
            except BaseException:
                if given := getattr(request.state, "line_answer", None):
                    with anyio.CancelScope(shield=True):
                        await run_in_threadpool(line_answers.finish, given[0], False)
                raise
            given = getattr(request.state, "line_answer", None)
            return line_answers.HandOver(response, request, *given) if given else response

        async def handler(request: Request):
            request.state.line_hand_over = True  # a pass becomes the record's verdict once it was sent (``line_answers``)
            try:
                return await answered(request)
            except (RequestValidationError, HTTPException) as error:
                body = (all(row["loc"][:1] == ("body",) for row in error.errors())
                        if isinstance(error, RequestValidationError) else error.status_code == 400)
                if not body or not leaves_record(request):
                    raise
            return await answered(Request(*without_photo(request.scope)))

        return handler


def refusal(data, limit):
    """Why this photo cannot be judged, as far as its size and header say, or None."""
    if not data:
        return "no_photo"
    if len(data) > limit:
        return "too_large"
    try:
        with Image.open(io.BytesIO(data)) as image:
            require_original(image)
    except ApiV2Error as error:
        return error.code
    except Image.DecompressionBombError:
        return "too_large"
    except (OSError, ValueError, SyntaxError):
        return "unreadable"
    return None


def broken(data):
    """Does decoding all of it fail? Asked only after an evaluation failed; a good photo is not decoded twice."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return True
    return False
