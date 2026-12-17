import asyncio
import httpx
import pytest
from fastapi import FastAPI, HTTPException, Response
from backend.assistant.catalogue import policy
from backend.assistant.runtime import APPROVAL_FIELDS, Runtime, approval_target
from backend.tests.test_api_v2 import server


def test_every_approval_has_preview(server):
    app, _ = server
    from backend.assistant.catalogue import catalogue

    entries = catalogue(app.openapi())
    assert {n for n, e in entries.items() if e["approval"]} == set(APPROVAL_FIELDS)
    with pytest.raises(HTTPException) as refused:
        approval_target("future_destructive_op", {})
    assert refused.value.status_code == 403
    args = dict(
        project_id="prj",
        model_id="model",
        body=dict(reason="independent_defect_missed", threshold=0.8, enabled=True, writtenReason="비교 기록을 확인했습니다."),
    )
    assert approval_target("anomaly_auto_ok", args) == {
        "model_id": "model",
        "project_id": "prj",
        **args["body"],
        "expectedRegionRevision": 0,
    }
    args["body"]["expectedRegionRevision"] = 3
    assert approval_target("anomaly_auto_ok", args) == {
        "model_id": "model",
        "project_id": "prj",
        **args["body"],
        "expectedRegionRevision": 3,
    }


def test_unlisted_image_route_has_title_and_returns_handle(tmp_path):
    app = FastAPI()

    @app.get(
        "/api/v2/preview",
        response_class=Response,
        summary="검사 화면",
        responses={200: {"content": {"image/png": {}}}},
        openapi_extra=policy("read"),
    )
    def sample():
        return Response(b"internal image", media_type="image/png")

    runtime = Runtime(app, tmp_path / "runtime")
    assert runtime.entries["sample"]["title"] == "검사 화면"
    runtime.event = lambda *args, **kwargs: None

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://app"
        ) as client:
            run = dict(
                client=client,
                id="run",
                actor="a",
                project="p",
                admin=False,
                usage={},
                handles={},
                session_hash="s",
                labels={},
            )
            result = await runtime.invoke(run, "sample", {})
            assert result == {"handle": next(iter(run["handles"]))}
            with runtime.db() as db:
                assert (
                    b"internal image"
                    in db.execute(
                        "SELECT content FROM uploads WHERE id=?", (result["handle"],)
                    ).fetchone()[0]
                )

    asyncio.run(check())
