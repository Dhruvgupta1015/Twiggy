"""Twiggy MCP server: the eight tools over streamable HTTP, served at /mcp.

Each MCP request must carry "Authorization: Bearer <token>". The HTTP middleware in
app/main.py rejects requests without a valid token, and each tool call resolves the
token again to find the user. No tool accepts a user id.

Tool behaviour lives in app/tools.py and is shared with Genie. This module only
declares the typed MCP signatures and opens a database connection per call.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from starlette.applications import Starlette

from app.config import Settings
from app.db import connect
from app.mcp_schemas import (
    CartOutput,
    CreateGroupOutput,
    GetMenuOutput,
    JoinGroupOutput,
    LeaveGroupOutput,
    OrderOutput,
    PreviewOrderOutput,
    SearchRestaurantsOutput,
)
from app.rate_limit import SlidingWindowRateLimiter, rate_limit_tool_error
from app.services.auth import user_id_for_token
from app.tools import TOOLS_BY_NAME, ToolContext, call_tool


def bearer_from_headers(headers: Any) -> str | None:
    if not headers:
        return None
    raw = headers.get("authorization") or headers.get("Authorization")
    if not raw:
        return None
    scheme, _, token = raw.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _invoke(
    ctx: Context,
    settings: Settings,
    name: str,
    args: dict[str, Any],
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> dict[str, Any]:
    token = bearer_from_headers(ctx.headers)
    conn = connect(settings.database_path)
    try:
        user_id = user_id_for_token(conn, token) if token else None
        if user_id is None:
            return {"ok": False, "error": {"code": "unauthorized", "message": "a valid bearer token is required"}}
        if rate_limiter is not None:
            allowed, retry_after = rate_limiter.check(user_id)
            if not allowed:
                return rate_limit_tool_error(retry_after)
        return call_tool(ToolContext(conn, user_id, settings), name, args)
    finally:
        conn.close()


def _description(name: str) -> str:
    return TOOLS_BY_NAME[name].description


def build_mcp_server(
    settings: Settings,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> MCPServer:
    """Build the MCP server bound to the app's settings (never to ambient environment variables)."""

    limiter = rate_limiter or SlidingWindowRateLimiter(limit=settings.rate_limit_per_minute, window_seconds=60.0)

    def invoke(ctx: Context, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return _invoke(ctx, settings, name, args, rate_limiter=limiter)

    mcp = MCPServer(
        name="twiggy",
        instructions=(
            "Twiggy food ordering. Use search_restaurants and get_menu to find food, add_to_cart to "
            "build a cart, preview_order to get a confirmation_id, and place_order only after the user "
            "confirms the preview. Results honour the user's diet and allergens. Use create_group, "
            "join_group, and leave_group for shared group carts, passing optional group_id to cart "
            "and order tools (only the host may place or cancel a group order)."
        ),
    )

    @mcp.tool(name="search_restaurants", description=_description("search_restaurants"))
    def search_restaurants(
        ctx: Context,
        city: Annotated[str | None, Field(max_length=60, description="City. Defaults to the profile city.")] = None,
        cuisine: Annotated[str | None, Field(max_length=60, description="Cuisine, for example Chinese.")] = None,
        veg_only: Annotated[bool, Field(description="Only vegetarian dishes.")] = False,
        max_dish_price: Annotated[int | None, Field(ge=0, le=100000, description="Max dish price in rupees.")] = None,
        min_spice: Annotated[int | None, Field(ge=0, le=5, description="Min spice level 0 to 5.")] = None,
        min_rating: Annotated[float | None, Field(ge=0, le=5, description="Min restaurant rating.")] = None,
        max_eta_minutes: Annotated[int | None, Field(ge=1, le=600, description="Max ETA in minutes.")] = None,
        max_distance_km: Annotated[float | None, Field(ge=0, le=200, description="Max distance in km.")] = None,
        include_closed: Annotated[bool, Field(description="Include closed restaurants.")] = False,
        limit: Annotated[int, Field(ge=1, le=25, description="Max results.")] = 10,
    ) -> SearchRestaurantsOutput:
        return invoke(ctx, "search_restaurants", {
            "city": city, "cuisine": cuisine, "veg_only": veg_only, "max_dish_price": max_dish_price,
            "min_spice": min_spice, "min_rating": min_rating, "max_eta_minutes": max_eta_minutes,
            "max_distance_km": max_distance_km, "include_closed": include_closed, "limit": limit,
        })

    @mcp.tool(name="get_menu", description=_description("get_menu"))
    def get_menu(
        ctx: Context,
        restaurant_id: Annotated[str, Field(pattern=r"^R\d{3}$", description="Restaurant id, for example R001.")],
        max_price: Annotated[int | None, Field(ge=0, le=100000, description="Max dish price in rupees.")] = None,
        min_spice: Annotated[int | None, Field(ge=0, le=5, description="Min spice level.")] = None,
        max_eta_minutes: Annotated[int | None, Field(ge=1, le=600, description="Max ETA in minutes.")] = None,
    ) -> GetMenuOutput:
        return invoke(ctx, "get_menu", {
            "restaurant_id": restaurant_id, "max_price": max_price,
            "min_spice": min_spice, "max_eta_minutes": max_eta_minutes,
        })

    @mcp.tool(name="add_to_cart", description=_description("add_to_cart"))
    def add_to_cart(
        ctx: Context,
        dish_id: Annotated[str, Field(pattern=r"^D\d{4}$", description="Dish id, for example D0001.")],
        quantity: Annotated[int, Field(ge=0, le=20, description="Set the quantity. 0 removes the dish.")],
        replace_restaurant: Annotated[bool, Field(description="Clear the cart if it holds another restaurant.")] = False,
        group_id: Annotated[str | None, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")] = None,
    ) -> CartOutput:
        return invoke(ctx, "add_to_cart", {
            "dish_id": dish_id, "quantity": quantity, "replace_restaurant": replace_restaurant,
            "group_id": group_id,
        })

    @mcp.tool(name="view_cart", description=_description("view_cart"))
    def view_cart(
        ctx: Context,
        group_id: Annotated[str | None, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")] = None,
    ) -> CartOutput:
        return invoke(ctx, "view_cart", {"group_id": group_id})

    @mcp.tool(name="preview_order", description=_description("preview_order"))
    def preview_order(
        ctx: Context,
        acknowledge_over_budget: Annotated[bool, Field(description="Only after the user agrees to go over budget.")] = False,
        confirm_high_value: Annotated[bool, Field(description="Only after the user agrees to a high-value order.")] = False,
        group_id: Annotated[str | None, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")] = None,
    ) -> PreviewOrderOutput:
        return invoke(ctx, "preview_order", {
            "acknowledge_over_budget": acknowledge_over_budget,
            "confirm_high_value": confirm_high_value,
            "group_id": group_id,
        })

    @mcp.tool(name="place_order", description=_description("place_order"))
    def place_order(
        ctx: Context,
        confirmation_id: Annotated[str, Field(min_length=8, max_length=64, description="From preview_order.")],
        group_id: Annotated[str | None, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")] = None,
    ) -> OrderOutput:
        return invoke(ctx, "place_order", {"confirmation_id": confirmation_id, "group_id": group_id})

    @mcp.tool(name="track_order", description=_description("track_order"))
    def track_order(
        ctx: Context,
        order_id: Annotated[str, Field(min_length=8, max_length=64, description="Order id.")],
    ) -> OrderOutput:
        return invoke(ctx, "track_order", {"order_id": order_id})

    @mcp.tool(name="cancel_order", description=_description("cancel_order"))
    def cancel_order(
        ctx: Context,
        order_id: Annotated[str, Field(min_length=8, max_length=64, description="Order id.")],
    ) -> OrderOutput:
        return invoke(ctx, "cancel_order", {"order_id": order_id})

    @mcp.tool(name="create_group", description=_description("create_group"))
    def create_group(ctx: Context) -> CreateGroupOutput:
        return invoke(ctx, "create_group", {})

    @mcp.tool(name="join_group", description=_description("join_group"))
    def join_group(
        ctx: Context,
        invite_code: Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Invite code from create_group.")],
    ) -> JoinGroupOutput:
        return invoke(ctx, "join_group", {"invite_code": invite_code})

    @mcp.tool(name="leave_group", description=_description("leave_group"))
    def leave_group(
        ctx: Context,
        group_id: Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Group id to leave.")],
    ) -> LeaveGroupOutput:
        return invoke(ctx, "leave_group", {"group_id": group_id})

    return mcp


MCP_PATH = "/mcp"


def mcp_http_app(mcp: MCPServer) -> Starlette:
    """Starlette app that serves the MCP endpoint at exactly /mcp.

    The caller copies its single route into the main FastAPI app (so the path is /mcp with
    no redirect) and runs its lifespan, which starts the session manager.
    DNS-rebinding checks are off: the bearer token is the access control, and hosting
    platforms serve the app under their own hostnames."""
    return mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
