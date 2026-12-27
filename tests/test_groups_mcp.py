"""End-to-end MCP tests for group orders over real Streamable HTTP."""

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


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory) -> Iterator[str]:
    db = tmp_path_factory.mktemp("groups_mcp") / "groups_mcp.db"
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


async def _call(base: str, token: str, name: str, args: dict):
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
    async with http:
        async with streamable_http_client(f"{base}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, args)
                assert result.is_error is False, result
                return result.structured_content


def test_group_order_full_flow_and_authorisation_over_mcp(server):
    host = _eval_token(server, diet="veg", city="Bengaluru", budget=5000)
    member = _eval_token(server, diet="veg", city="Bengaluru", budget=5000)
    outsider = _eval_token(server, diet="veg", city="Bengaluru", budget=5000)

    async def scenario():
        created = await _call(server, host, "create_group", {})
        assert created["ok"], created
        gid = created["data"]["group_id"]
        invite_code = created["data"]["invite_code"]

        joined = await _call(server, member, "join_group", {"invite_code": invite_code})
        assert joined["ok"], joined
        assert joined["data"]["group_id"] == gid

        search = await _call(server, member, "search_restaurants", {"limit": 1})
        rid = search["data"]["restaurants"][0]["id"]
        menu = await _call(server, member, "get_menu", {"restaurant_id": rid})
        dish_id = menu["data"]["dishes"][0]["id"]

        added = await _call(server, member, "add_to_cart", {"dish_id": dish_id, "quantity": 1, "group_id": gid})
        assert added["ok"], added
        assert added["data"]["group_id"] == gid

        # Host previews and places the group order.
        preview = await _call(server, host, "preview_order", {"group_id": gid})
        assert preview["ok"] and preview["data"]["status"] == "ready", preview
        conf_id = preview["data"]["confirmation_id"]

        placed = await _call(server, host, "place_order", {"confirmation_id": conf_id, "group_id": gid})
        assert placed["ok"], placed
        order_id = placed["data"]["order_id"]
        assert placed["data"]["group_id"] == gid

        # Member can track; outsider gets not_found.
        member_track = await _call(server, member, "track_order", {"order_id": order_id})
        assert member_track["ok"], member_track
        assert member_track["data"]["group_id"] == gid

        outsider_track = await _call(server, outsider, "track_order", {"order_id": order_id})
        assert outsider_track["ok"] is False
        assert outsider_track["error"]["code"] == "not_found"

        # Member cannot cancel (not_host); host can cancel while PLACED/ACCEPTED.
        member_cancel = await _call(server, member, "cancel_order", {"order_id": order_id})
        assert member_cancel["ok"] is False
        assert member_cancel["error"]["code"] == "not_host"

        host_cancel = await _call(server, host, "cancel_order", {"order_id": order_id})
        assert host_cancel["ok"], host_cancel
        assert host_cancel["data"]["status"] == "CANCELLED"

    asyncio.run(scenario())
