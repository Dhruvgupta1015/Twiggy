"""HTTP routes for accounts, profile, cart, orders and the eval token endpoint.

The Genie chat route lives in app/genie/routes.py. Every route that touches user data
resolves the bearer token first, and every query filters by that user's id.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.config import Settings
from app.db import connect
from app.errors import ServiceError
from app.models import EvalTokenIn, LoginIn, ProfileIn, SignupIn
from app.services import auth
from app.tools import ToolContext, call_tool

router = APIRouter()


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_conn(settings: Settings = Depends(get_settings_dep)) -> Iterator[Any]:
    conn = connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def current_user_id(
    authorization: str | None = Header(default=None),
    conn: Any = Depends(get_conn),
) -> str:
    token = _bearer(authorization)
    user_id = auth.user_id_for_token(conn, token) if token else None
    if user_id is None:
        raise ServiceError("unauthorized", "a valid bearer token is required")
    return user_id


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, conn: Any = Depends(get_conn)) -> dict[str, Any]:
    token = auth.signup(conn, body, _now())
    return {"token": token}


@router.post("/api/auth/login")
def login(body: LoginIn, conn: Any = Depends(get_conn)) -> dict[str, Any]:
    token = auth.login(conn, body.email, body.password, _now())
    return {"token": token}


@router.get("/api/me")
def me(user_id: str = Depends(current_user_id), conn: Any = Depends(get_conn)) -> dict[str, Any]:
    return auth.get_profile(conn, user_id)


@router.put("/api/profile")
def update_profile(
    body: ProfileIn,
    user_id: str = Depends(current_user_id),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return auth.update_profile(conn, user_id, body, _now())


@router.post("/api/eval/token", status_code=status.HTTP_201_CREATED)
def eval_token(
    body: EvalTokenIn,
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    if not settings.enable_eval_token:
        raise HTTPException(status_code=404, detail="not found")
    token = auth.create_eval_user(conn, body, _now())
    return {"token": token}


@router.get("/api/cart")
def cart(
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    result = call_tool(ToolContext(conn, user_id, settings, clock=_now), "view_cart", {})
    if not result["ok"]:
        raise ServiceError(result["error"]["code"], result["error"]["message"])
    return result["data"]


@router.get("/api/orders/{order_id}")
def order(
    order_id: str,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    result = call_tool(
        ToolContext(conn, user_id, settings, clock=_now), "track_order", {"order_id": order_id}
    )
    if not result["ok"]:
        raise ServiceError(result["error"]["code"], result["error"]["message"])
    return result["data"]


def error_response(exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})
