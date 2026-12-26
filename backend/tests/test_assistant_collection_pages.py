"""A continuation must follow the last item disclosed, including when the provider asks for 500."""

import asyncio

import httpx
import pytest
from fastapi import HTTPException

from backend.tests.test_team_assistant import session
from backend.tests.test_team_server import ORIGIN

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def invoke(session, monkeypatch):
    runtime = session[0].state.assistant
    events = []
    monkeypatch.setattr(runtime, "event", lambda *args, **data: events.append(data))

    def request(name, args, serve, *, scoped=True):
        async def run():
            async with httpx.AsyncClient(base_url=ORIGIN, transport=httpx.MockTransport(serve)) as client:
                state = dict(project="selected" if scoped else None, labels={}, actor="reader",
                             usage=0, admin=True, client=client)
                return await runtime.invoke(state, name, args)

        return asyncio.run(run())

    request.events = events
    return request


def test_provider_can_reach_every_item_in_cursor_order(invoke):
    values = [(n * 43) % 151 + 1 for n in range(151)]
    for name in ("inspection_results", "decisions", "search_decisions", "list_photos", "excluded_photos"):
        photos = name in {"list_photos", "excluded_photos"}
        cursor = "cursor" if photos else "after"
        identifier = "decisionId" if name.endswith("decisions") else "id"

        def key(n):
            if name == "inspection_results":
                return n
            return f"p_{n:032x}" if photos else f"d_{n:032x}"

        def marker(n):
            if photos:
                stamp = float(n).hex()
                return f"{key(n)}~{stamp}" if name == "list_photos" else f"{stamp}~{key(n)}"
            return key(n)

        limits = []

        def serve(req):
            params = req.url.params
            start = 0
            if cursor in params:
                start = [str(marker(n)) for n in values].index(params[cursor]) + 1
            limit = int(params["limit"])
            limits.append(limit)
            page = values[start:start + limit]
            rows = [{identifier: key(n), "name": "확인용.png"} for n in page]
            more = marker(page[-1]) if start + len(page) < len(values) else None
            return httpx.Response(200, json=dict(items=rows, nextCursor=more))

        args = dict(project_id="selected", limit=150)
        if name == "inspection_results":
            args.update(jid="b" * 32, order="defect")
        if name == "search_decisions":
            args.update(q="확인")
        collected = []
        for _ in range(3):
            result = invoke(name, args, serve)
            assert invoke.events[-1]["result"] == result
            assert all("name" not in row for row in result["items"])
            collected.extend(row[identifier] for row in result["items"])
            if not result.get("nextCursor"):
                break
            args[cursor] = result["nextCursor"]
        assert collected == [key(n) for n in values], name
        assert limits == [100, 100]
        if name == "inspection_results":
            assert result["runId"] == args["jid"]


def test_next_offset_uses_the_page_actually_returned(invoke):
    def serve(req):
        limit, offset = (int(req.url.params[field]) for field in ("limit", "offset"))
        rows = [dict(id=n) for n in range(offset, min(154, offset + limit))]
        return httpx.Response(200, json={"items": rows})

    for name in ("list_inspections", "project_models", "review_queue", "disagreements", "server_queue",
                 "list_inference_keys", "list_registered_folders", "list_projects", "home_summary"):
        args = dict(limit=500, offset=3)
        if name not in {"list_registered_folders", "server_queue", "list_projects", "home_summary"}:
            args["project_id"] = "selected"
        page = invoke(name, args, serve, scoped=name not in {"list_projects", "home_summary"})
        assert page["nextOffset"] == 103, name
        args["offset"] = page["nextOffset"]
        last = invoke(name, args, serve, scoped="project_id" in args)
        assert "nextOffset" not in last
        assert [row["id"] for row in page["items"] + last["items"]] == list(range(3, 154))
    small = invoke("list_inspections", dict(project_id="selected", offset=6, limit=17), serve)
    assert len(small["items"]) == 17 and small["nextOffset"] == 23


def test_bounded_reads_keep_scope_and_download_limit(invoke):
    def projects(req):
        rows = [dict(id="other")] * 120 + [dict(id="selected")]
        return httpx.Response(200, json={"items": rows[:int(req.url.params["limit"])]})

    assert invoke("list_projects", {"limit": 500}, projects) == {"items": [{"id": "selected"}]}

    def download(req):
        assert req.url.params["limit"] == "750"
        return httpx.Response(200)

    for fmt in ("csv", "jsonl"):
        args = dict(project_id="selected", limit=750, format=fmt)
        assert invoke("decisions", args, download) == {"downloadReady": True}
        assert "limit=750" in invoke.events[-1]["result"]["downloadUrl"]


def test_invalid_limit_and_omitted_continuation_never_report_success(invoke):
    def serve(req):
        return httpx.Response(200, json={"items": [{"decisionId": "d_01"}], "nextCursor": "invalid cursor"})

    for name, limit in (("decisions", True), ("decisions", 1001), ("search_decisions", 201),
                        ("list_photos", 501), ("excluded_photos", 500.5), ("list_inspections", -1)):
        with pytest.raises(HTTPException) as exc:
            invoke(name, dict(project_id="selected", limit=limit), serve)
        assert exc.value.status_code == 422
    one = [{"decisionId": "d_01"}]
    for response in (
        {"items": one, "nextCursor": "invalid cursor"},
        {"items": one, "nextCursor": "d_02"},
        {"items": one},
        {"items": one * 2, "nextCursor": None},
        {"items": [{}], "nextCursor": None},
    ):
        with pytest.raises(HTTPException) as exc:
            invoke("decisions", dict(project_id="selected", limit=1),
                   lambda req: httpx.Response(200, json=response))
        assert exc.value.status_code == 502
    assert not any("result" in event for event in invoke.events)


def test_tool_help_explains_the_cursor_and_preserves_api_contract(session):
    runtime = session[0].state.assistant
    tools = {tool["name"]: tool["parameters"]["properties"]
             for tool in runtime.tools(dict(admin=True, project=None))}
    for name in ("inspection_results", "search_decisions", "list_photos", "excluded_photos", "decisions"):
        limit = tools[name]["limit"]
        assert "nextCursor" in limit["description"]
        assert limit["maximum"] == (1000 if name == "decisions" else 100)
    assert "nextOffset" in tools["list_inspections"]["limit"]["description"]
    props = runtime.entries["search_decisions"]["schema"]["properties"]
    assert props["limit"]["maximum"] == 200


def test_home_offset_includes_projects_without_a_summary(invoke):
    def serve(req):
        start = int(req.url.params.get("offset", "0"))
        rows = [dict(projectId=str(n)) for n in range(start, min(103, start + 100))]
        return httpx.Response(200, json=dict(places=len(rows), items=rows if start else rows[1:]))

    first = invoke("home_summary", {}, serve, scoped=False)
    assert first["nextOffset"] == 100 and len(first["items"]) == 99
    last = invoke("home_summary", dict(offset=first["nextOffset"]), serve, scoped=False)
    assert len(last["items"]) == 3 and "nextOffset" not in last
