"""Twiggy application: HTTP API, Genie chat and the MCP endpoint, in one FastAPI app.

Run locally:   uvicorn app.main:app --reload
Production:    uvicorn app.main:app --host 0.0.0.0 --port $PORT   (single worker, see README)
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import api, groups_routes
from app.config import Settings, get_settings
from app.db import connect
from app.errors import ServiceError
from app.genie import routes as genie_routes
from app.mcp_server import MCP_PATH, bearer_from_headers, build_mcp_server, mcp_http_app
from app.rate_limit import SlidingWindowRateLimiter
from app.seed import ensure_catalog
from app.services.auth import user_id_for_token


def create_app(settings: Settings | None = None, provider_factory=None) -> FastAPI:
    settings = settings or get_settings()
    rate_limiter = SlidingWindowRateLimiter(limit=settings.rate_limit_per_minute, window_seconds=60.0)
    mcp_app = mcp_http_app(build_mcp_server(settings, rate_limiter=rate_limiter))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        ensure_catalog(settings.database_path, settings.data_dir)
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(title="Twiggy", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.provider_factory = provider_factory or genie_routes.default_provider
    app.state.rate_limiter = rate_limiter

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Retry-After"],
        allow_credentials=False,
    )

    @app.middleware("http")
    async def require_token_for_mcp(request: Request, call_next):
        if request.url.path == MCP_PATH and request.method != "OPTIONS":
            token = bearer_from_headers(request.headers)
            valid = False
            if token:
                conn = connect(settings.database_path)
                try:
                    valid = user_id_for_token(conn, token) is not None
                finally:
                    conn.close()
            if not valid:
                return JSONResponse(
                    status_code=401,
                    content={"error": {"code": "unauthorized", "message": "a valid bearer token is required"}},
                    headers={"WWW-Authenticate": 'Bearer realm="twiggy"'},
                )
        return await call_next(request)

    @app.exception_handler(ServiceError)
    async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
        resp = api.error_response(exc)
        if exc.code == "rate_limited":
            retry_after = exc.details.get("retry_after_seconds", 1)
            resp.headers["Retry-After"] = str(max(1, int(retry_after)))
        return resp

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api.router)
    app.include_router(groups_routes.router)
    app.include_router(genie_routes.router)
    # Serve the MCP endpoint at exactly /mcp (no redirect), using the SDK's own route.
    app.router.routes.append(mcp_app.routes[0])
    return app


app = create_app()
