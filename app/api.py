"""HTTP routes for accounts, profile, cart, orders and the eval token endpoint.

The Genie chat route lives in app/genie/routes.py. Every route that touches user data
resolves the bearer token first, and every query filters by that user's id.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from app.config import Settings
from app.db import connect
from app.errors import ServiceError
from app.models import CartItemIn, EvalTokenIn, LoginIn, PlaceOrderIn, PreviewOrderIn, ProfileIn, SignupIn
from app.services import auth
from app.services import catalog
from app.services import orders as order_service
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


def _unwrap(result: dict[str, Any]) -> dict[str, Any]:
    if not result["ok"]:
        err = result["error"]
        details = err.get("details")
        kwargs = details if isinstance(details, dict) else {"issues": details} if details is not None else {}
        raise ServiceError(err["code"], err["message"], **kwargs)
    return result["data"]


@router.get("/api/cities")
def cities(conn: Any = Depends(get_conn)) -> dict[str, Any]:
    return {"cities": catalog.known_cities(conn)}


@router.get("/api/restaurants")
def search_restaurants(
    city: str | None = Query(default=None, max_length=60),
    cuisine: str | None = Query(default=None, max_length=60),
    veg_only: bool = Query(default=False),
    max_dish_price: int | None = Query(default=None, ge=0, le=100000),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1, le=600),
    include_closed: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=25),
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now),
            "search_restaurants",
            {
                "city": city,
                "cuisine": cuisine,
                "veg_only": veg_only,
                "max_dish_price": max_dish_price,
                "min_spice": min_spice,
                "min_rating": min_rating,
                "max_eta_minutes": max_eta_minutes,
                "include_closed": include_closed,
                "limit": limit,
            },
        )
    )


@router.get("/api/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    max_price: int | None = Query(default=None, ge=0, le=100000),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1, le=600),
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now),
            "get_menu",
            {
                "restaurant_id": restaurant_id,
                "max_price": max_price,
                "min_spice": min_spice,
                "max_eta_minutes": max_eta_minutes,
            },
        )
    )


@router.get("/api/cart")
def cart(
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(call_tool(ToolContext(conn, user_id, settings, clock=_now), "view_cart", {}))


@router.put("/api/cart/items")
def set_cart_item(
    body: CartItemIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now),
            "add_to_cart",
            {
                "dish_id": body.dish_id,
                "quantity": body.quantity,
                "replace_restaurant": body.replace_restaurant,
            },
        )
    )


@router.post("/api/orders/preview")
def preview_order_route(
    body: PreviewOrderIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now),
            "preview_order",
            {
                "acknowledge_over_budget": body.acknowledge_over_budget,
                "confirm_high_value": body.confirm_high_value,
            },
        )
    )


@router.post("/api/orders/place", status_code=status.HTTP_201_CREATED)
def place_order_route(
    body: PlaceOrderIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now),
            "place_order",
            {"confirmation_id": body.confirmation_id},
        )
    )


@router.get("/api/orders")
def list_orders(
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    now = _now()
    rows = conn.execute(
        "SELECT id FROM orders WHERE user_id = ? ORDER BY placed_at DESC LIMIT 50",
        (user_id,),
    ).fetchall()
    return {
        "orders": [
            order_service.order_view(conn, user_id, row["id"], now, settings.sim_speed)
            for row in rows
        ]
    }


@router.get("/api/orders/{order_id}")
def order(
    order_id: str,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now), "track_order", {"order_id": order_id}
        )
    )


@router.post("/api/orders/{order_id}/cancel")
def cancel_order_route(
    order_id: str,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return _unwrap(
        call_tool(
            ToolContext(conn, user_id, settings, clock=_now), "cancel_order", {"order_id": order_id}
        )
    )


def error_response(exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})
