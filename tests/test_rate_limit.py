"""Tests for per-user sliding-window rate limiting on Genie chat and MCP tool calls."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from pathlib import Path

import httpx
import httpx2
import uvicorn
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.genie.llm import LLMResponse
from app.main import create_app
from app.rate_limit import RATE_LIMIT_MESSAGE, SlidingWindowRateLimiter
from tests.conftest import eval_user, make_settings


class _FakeProvider:
    def generate(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        return LLMResponse(text="Hello from fake Genie.", tool_calls=(), model_content={"role": "model", "parts": []})


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _make_client(tmp_path: Path, limit: int = 2) -> tuple[TestClient, object]:
    app = create_app(
        settings=make_settings(tmp_path / "rl.db", rate_limit_per_minute=limit),
        provider_factory=lambda _: _FakeProvider(),
    )
    return TestClient(app), app


def test_limiter_resets_after_window_with_fake_clock() -> None:
    now = [100.0]
    limiter = SlidingWindowRateLimiter(limit=2, window_seconds=60.0, clock=lambda: now[0])

    assert limiter.check("user-a") == (True, 0)
    now[0] = 110.0
    assert limiter.check("user-a") == (True, 0)

    allowed, retry_after = limiter.check("user-a")
    assert allowed is False
    assert retry_after == 50  # expires at 160.0, current time is 110.0

    # Other user is independent.
    assert limiter.check("user-b") == (True, 0)

    # Advance past first request (160.0), one slot opens up.
    now[0] = 160.0
    assert limiter.check("user-a") == (True, 0)
    assert limiter.check("user-a")[0] is False

    # Advance past all timestamps; buckets prune cleanly.
    now[0] = 250.0
    assert limiter.check("user-a") == (True, 0)


def test_genie_chat_rate_limit_and_user_isolation(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path, limit=2)
    with client:
        user_a = eval_user(client)
        user_b = eval_user(client)

        # Unauthenticated calls get 401 and must not consume quota.
        for _ in range(3):
            unauth = client.post("/api/genie/chat", json={"conversation_id": "conv_unauth", "message": "hi"})
            assert unauth.status_code == 401

        # First 2 calls for user A pass.
        for i in range(2):
            ok = client.post(
                "/api/genie/chat",
                headers=user_a,
                json={"conversation_id": f"conv_a_{i:04d}", "message": "hi"},
            )
            assert ok.status_code == 200, ok.text

        # 3rd call for user A returns 429 rate_limited + Retry-After.
        limited = client.post(
            "/api/genie/chat",
            headers=user_a,
            json={"conversation_id": "conv_a_0003", "message": "hi"},
        )
        assert limited.status_code == 429
        body = limited.json()
        assert body["error"]["code"] == "rate_limited"
        assert body["error"]["message"] == RATE_LIMIT_MESSAGE
        assert int(limited.headers["Retry-After"]) >= 1

        # User B is unaffected and still passes.
        ok_b = client.post(
            "/api/genie/chat",
            headers=user_b,
            json={"conversation_id": "conv_b_0001", "message": "hi"},
        )
        assert ok_b.status_code == 200

        # Non-expensive reads like /health and /api/restaurants remain unlimited.
        for _ in range(5):
            assert client.get("/health").status_code == 200
            assert client.get("/api/restaurants", headers=user_a).status_code == 200


def test_genie_chat_window_reset_via_injected_clock(tmp_path: Path) -> None:
    now = [10.0]
    client, app = _make_client(tmp_path, limit=1)
    app.state.rate_limiter._clock = lambda: now[0]

    with client:
        headers = eval_user(client)
        r1 = client.post("/api/genie/chat", headers=headers, json={"conversation_id": "conv_clk_01", "message": "hi"})
        assert r1.status_code == 200

        r2 = client.post("/api/genie/chat", headers=headers, json={"conversation_id": "conv_clk_02", "message": "hi"})
        assert r2.status_code == 429
        assert int(r2.headers["Retry-After"]) == 60

        now[0] = 71.0
        r3 = client.post("/api/genie/chat", headers=headers, json={"conversation_id": "conv_clk_03", "message": "hi"})
        assert r3.status_code == 200


def test_mcp_tool_calls_return_rate_limited_tool_error(tmp_path: Path) -> None:
    db = tmp_path / "mcp_rl.db"
    app = create_app(settings=make_settings(db, rate_limit_per_minute=2))
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server_obj = uvicorn.Server(config)
    thread = threading.Thread(target=server_obj.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server_obj.started and time.time() < deadline:
        time.sleep(0.05)
    assert server_obj.started, "uvicorn did not start"

    base = f"http://127.0.0.1:{port}"
    try:
        # Unauthenticated MCP requests still return 401.
        r_unauth = httpx.post(f"{base}/mcp", json={})
        assert r_unauth.status_code == 401

        tok = httpx.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        async def run_calls() -> list[dict]:
            async with httpx2.AsyncClient(headers=headers, timeout=30) as http_client:
                async with streamable_http_client(f"{base}/mcp", http_client=http_client) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        # Listing tools must not consume tool-call quota.
                        await session.list_tools()
                        payloads = []
                        for _ in range(3):
                            res = await session.call_tool("view_cart", {})
                            assert not res.is_error
                            payloads.append(json.loads(res.content[0].text))
                        return payloads

        results = asyncio.run(run_calls())
        assert results[0]["ok"] is True
        assert results[1]["ok"] is True
        assert results[2]["ok"] is False
        assert results[2]["error"]["code"] == "rate_limited"
        assert results[2]["error"]["message"] == RATE_LIMIT_MESSAGE
        assert results[2]["error"]["details"]["retry_after_seconds"] >= 1
    finally:
        server_obj.should_exit = True
        thread.join(timeout=10)
