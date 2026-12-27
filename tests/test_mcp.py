"""The MCP endpoint, tested over the real streamable-HTTP protocol with the official client.

A real uvicorn server runs on a free local port for the duration of the module. Each test
gets a fresh eval user through the HTTP API, then drives the tools with the MCP client.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Iterator

import httpx
import httpx2
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app
from tests.conftest import make_settings

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "create_group",
    "join_group",
    "leave_group",
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory) -> Iterator[str]:
    db = tmp_path_factory.mktemp("mcp") / "mcp.db"
    app = create_app(settings=make_settings(db))
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server_obj = uvicorn.Server(config)
    thread = threading.Thread(target=server_obj.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server_obj.started and time.time() < deadline:
        time.sleep(0.05)
    assert server_obj.started, "uvicorn did not start"
    yield f"http://127.0.0.1:{port}"
    server_obj.should_exit = True
    thread.join(timeout=10)


def _eval_token(base: str, **profile) -> str:
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000}
    body.update(profile)
    response = httpx.post(f"{base}/api/eval/token", json=body, timeout=20)
    assert response.status_code == 201, response.text
    return response.json()["token"]


class _Bearer(httpx2.Auth):
    def __init__(self, token: str) -> None:
        self._token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self._token}"
        yield request


async def _session(base: str, token: str):
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
    return http


def _run(coro):
    return asyncio.run(coro)


def test_mcp_rejects_missing_or_bad_token(server):
    assert httpx.post(f"{server}/mcp", json={}, timeout=10).status_code == 401
    bad = httpx.post(
        f"{server}/mcp",
        json={},
        headers={"Authorization": "Bearer nope"},
        timeout=10,
    )
    assert bad.status_code == 401
    assert "WWW-Authenticate" in bad.headers


def test_mcp_lists_exactly_the_eight_tools_with_typed_schemas(server):
    token = _eval_token(server)

    async def scenario():
        http = await _session(server, token)
        async with streamable_http_client(f"{server}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                return {t.name: t for t in listed.tools}

    tools = _run(scenario())
    assert set(tools) == EXPECTED_TOOLS
    for name, tool in tools.items():
        assert tool.input_schema["type"] == "object", name
        assert tool.description, name
    add_props = tools["add_to_cart"].input_schema["properties"]
    assert add_props["quantity"]["minimum"] == 0
    assert add_props["quantity"]["maximum"] == 20
    assert "dish_id" in tools["add_to_cart"].input_schema["required"]
    assert "user_id" not in str(tools["place_order"].input_schema)


def test_mcp_tools_expose_formal_output_schemas(server):
    token = _eval_token(server)

    async def scenario():
        http = await _session(server, token)
        async with streamable_http_client(f"{server}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                return {t.name: t for t in listed.tools}

    tools = _run(scenario())
    assert set(tools) == EXPECTED_TOOLS
    for name, tool in tools.items():
        schema = tool.output_schema
        assert isinstance(schema, dict) and schema, f"{name} missing outputSchema"
        assert schema.get("type") == "object", f"{name} outputSchema not object"
        props = schema.get("properties", {})
        assert {"ok", "data", "error"} <= set(props), f"{name} missing envelope keys"
    # Ensure restaurant description never appears in restaurant output schemas.
    for name in ("search_restaurants", "get_menu"):
        defs = tools[name].output_schema.get("$defs", {})
        assert "description" not in defs.get("RestaurantPublic", {}).get("properties", {})
        assert "description" not in defs.get("RestaurantSearchEntry", {}).get("properties", {})


def test_full_order_flow_over_mcp(server):
    token = _eval_token(server, diet="veg", allergens=["peanut"], city="Pune", budget=5000)

    async def call(session, name, args):
        result = await session.call_tool(name, args)
        assert result.is_error is False, result
        return result.structured_content

    async def scenario():
        http = await _session(server, token)
        async with streamable_http_client(f"{server}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                search = await call(session, "search_restaurants", {"limit": 5})
                assert search["ok"], search
                restaurant_id = search["data"]["restaurants"][0]["id"]

                menu = await call(session, "get_menu", {"restaurant_id": restaurant_id})
                dish = menu["data"]["dishes"][0]
                assert dish["veg_type"] == "veg"
                assert "peanut" not in dish["allergens"]

                added = await call(session, "add_to_cart", {"dish_id": dish["id"], "quantity": 2})
                assert added["ok"], added

                # Placing before a preview must fail: there is no confirmation id yet.
                bogus = await call(session, "place_order", {"confirmation_id": "not-a-real-id"})
                assert bogus["error"]["code"] == "confirmation_invalid"

                preview = await call(session, "preview_order", {})
                assert preview["data"]["status"] == "ready", preview
                placed = await call(
                    session, "place_order", {"confirmation_id": preview["data"]["confirmation_id"]}
                )
                assert placed["ok"], placed
                order_id = placed["data"]["order_id"]

                tracked = await call(session, "track_order", {"order_id": order_id})
                assert tracked["data"]["status"] in ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")

                cancelled = await call(session, "cancel_order", {"order_id": order_id})
                assert cancelled["ok"]
                assert cancelled["data"]["status"] == "CANCELLED"
                return order_id

    order_id = _run(scenario())
    assert order_id


def test_invalid_arguments_return_structured_error_over_mcp(server):
    token = _eval_token(server)

    async def scenario():
        http = await _session(server, token)
        async with streamable_http_client(f"{server}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                try:
                    result = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 99})
                except Exception as exc:  # a transport-level rejection is also an acceptable outcome
                    return {"is_error": True, "text": str(exc)}
                return {"is_error": result.is_error, "text": result.content[0].text if result.content else ""}

    outcome = _run(scenario())
    assert outcome["is_error"] is True
    assert "quantity" in outcome["text"]
