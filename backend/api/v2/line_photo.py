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
            require_one_meaning(request, await request.form())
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


def require_one_meaning(request, form):
    """A request that says two things is refused before anything is judged or recorded: two photos for one part, or one
    query item with two different values. Which of them the device meant is not for the server to choose."""
    if len(form.getlist("file")) > 1:
        raise ApiV2Error(422, "several_photos", "요청 하나에 사진이 여러 장 있습니다. 부품마다 사진 한 장만 보내십시오.")
    said = {}
    for name, value in request.query_params.multi_items():
        if said.setdefault(name, value) != value:
            raise ApiV2Error(422, "repeated_parameter", "같은 쿼리 항목을 서로 다른 값으로 두 번 보냈습니다. 항목마다 값을 하나만 보내십시오.")


def require_photo(data, limit):
    """For a request nobody could find again: what the server does not take is refused, and nothing is recorded."""
    if len(data) > limit:
        raise ApiV2Error(413, "too_large", "사진이 너무 큽니다.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            require_original(image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass  # judged, and answered, as any photo that cannot be read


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
