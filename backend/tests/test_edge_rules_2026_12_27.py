"""The line deadline includes the time before the model is asked."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from starlette.requests import Request

from backend.api.v2 import line_inference, store
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key, own_pass  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

pytestmark = pytest.mark.usefixtures("opened_release")


@pytest.mark.parametrize("where", ["lock", "both", "body", "load", "trial", "record", "resend"])
def test_receipt_deadline(reviewers, own_pass, monkeypatch, where):
    api, _, base, project = reviewers
    key = line_key(api, base, "검사")
    params = dict(timeoutSeconds=5)
    if where == "both":
        params.update(remainingMs=60_000)
    if where == "trial":
        run = "0123456789abcdef"
        api.post(base + "/line-commissioning", headers={"Authorization": "Bearer " + key["key"]},
                 json=dict(run=run, seconds=60)).raise_for_status()
        params.update(commissioningRun=run)

    def send(name):
        return infer(api, base, key, png(dot=0), request=name, **params).raise_for_status().json()

    if where == "resend":
        assert send("edge")["verdict"] == send("edge")["verdict"] == "합격"
    # Advance only the line reader's clock, at a known stage after HTTP receipt.
    clock = Mock(wraps=time)
    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "time", clock)

        def expire():
            clock.monotonic.return_value = time.monotonic() + 6

        if where in ("lock", "both"):
            lock, waiting = store.project_lock, Event()

            def observed(p):
                waiting.set()
                return lock(p)

            patch.setattr(store, "project_lock", observed)
            with ThreadPoolExecutor(1) as pool:
                with lock(project):
                    pending = pool.submit(send, "edge")
                    assert waiting.wait(10)
                    expire()
                answer = pending.result(10)
        else:
            if where == "body":
                stream = Request.stream

                async def slow(request):
                    async for chunk in stream(request):
                        expire()
                        yield chunk

                patch.setattr(Request, "stream", slow)
            else:
                name = {"load": "prepare_line_model", "record": "_settings", "resend": "current_answer",
                        "trial": "evaluate"}[where]
                real = getattr(line_inference, name)

                def late(*args, **kwargs):
                    result = real(*args, **kwargs)
                    expire()
                    return result

                patch.setattr(line_inference, name, late)
            answer = send("edge")
    assert (answer["verdict"], answer["reasons"]) == ("재검", ["timeout"])
    assert send("next")["verdict"] == "합격"
