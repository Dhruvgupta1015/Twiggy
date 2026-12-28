"""POST /api/genie/chat: streams the agent's steps as server-sent events."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse

from app.config import Settings
from app.db import connect
from app.errors import ServiceError
from app.genie import store
from app.genie.agent import GenieAgent
from app.genie.llm import GeminiProvider, LLMProvider
from app.models import ChatIn
from app.rate_limit import SlidingWindowRateLimiter, rate_limit_error
from app.services.auth import user_id_for_token

router = APIRouter()

ProviderFactory = Callable[[Settings], LLMProvider | None]


def default_provider(settings: Settings) -> LLMProvider | None:
    if not settings.gemini_api_key:
        return None
    return GeminiProvider(settings.gemini_api_key, settings.gemini_model)


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/api/genie/chat")
def chat(
    body: ChatIn,
    request: Request,
    authorization: str | None = Header(default=None),
) -> StreamingResponse:
    settings: Settings = request.app.state.settings
    factory: ProviderFactory = request.app.state.provider_factory

    conn = connect(settings.database_path)
    try:
        token = _bearer(authorization)
        user_id = user_id_for_token(conn, token) if token else None
    finally:
        conn.close()
    if user_id is None:
        raise ServiceError("unauthorized", "a valid bearer token is required")

    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    allowed, retry_after = limiter.check(user_id)
    if not allowed:
        raise rate_limit_error(retry_after)

    provider = factory(settings)
    if provider is None:
        raise ServiceError("llm_not_configured", "the Genie language model is not configured on this server")

    def stream() -> Iterator[str]:
        stream_conn = connect(settings.database_path)
        try:
            agent = GenieAgent(conn=stream_conn, user_id=user_id, settings=settings, provider=provider)
            for event in agent.chat(body.conversation_id, body.message):
                yield _sse(event)
        except Exception:  # never leak internals to the client; details stay in the server log
            yield _sse({"type": "error", "code": "internal_error", "message": "something went wrong"})
            yield _sse({"type": "done", "turn_id": None, "tool_calls": 0})
        finally:
            stream_conn.close()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/genie/history")
def history(
    request: Request,
    conversation_id: str = Query(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Return user-scoped conversation history without internal thought signatures."""
    settings: Settings = request.app.state.settings
    conn = connect(settings.database_path)
    try:
        token = _bearer(authorization)
        user_id = user_id_for_token(conn, token) if token else None
        if user_id is None:
            raise ServiceError("unauthorized", "a valid bearer token is required")
        items = store.load(
            conn,
            user_id=user_id,
            conversation_id=conversation_id,
            limit=settings.genie_history_limit,
        )
    finally:
        conn.close()
    cleaned: list[dict[str, Any]] = []
    for item in items:
        if item["kind"] == "tool_call":
            cleaned.append({"kind": "tool_call", "name": item["name"], "args": item["args"]})
        else:
            cleaned.append(item)
    return {"messages": cleaned}
