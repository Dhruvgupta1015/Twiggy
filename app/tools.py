"""The eight Twiggy tools, defined once and shared by the MCP server and Genie.

Every tool takes a ToolContext (database connection, authenticated user, clock) and
validated arguments. The LLM and MCP clients never pass a user id, so they cannot act
for another user.

call_tool() never raises for expected failures. It returns {"ok": false, "error": {...}}
so the caller (an LLM or an MCP client) can read the reason and recover.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings
from app.errors import ServiceError
from app.services import cart as cart_service
from app.services import catalog
from app.services import groups as group_service
from app.services import orders as order_service
from app.services.auth import get_profile


@dataclass
class ToolContext:
    conn: sqlite3.Connection
    user_id: str
    settings: Settings
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    turn_id: str | None = None


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRestaurantsArgs(_Args):
    city: str | None = Field(default=None, max_length=60, description="City to search. Defaults to the user's profile city.")
    cuisine: str | None = Field(default=None, max_length=60, description="Cuisine name, for example 'Chinese' or 'Biryani'.")
    veg_only: bool = Field(default=False, description="Only show vegetarian dishes, in addition to the user's diet rules.")
    max_dish_price: int | None = Field(default=None, ge=0, le=100000, description="Maximum price of a dish in rupees.")
    min_spice: int | None = Field(default=None, ge=0, le=5, description="Minimum spice level (0 to 5).")
    min_rating: float | None = Field(default=None, ge=0, le=5, description="Minimum restaurant rating.")
    max_eta_minutes: int | None = Field(default=None, ge=1, le=600, description="Maximum delivery ETA in minutes: prep time plus travel time.")
    max_distance_km: float | None = Field(default=None, ge=0, le=200, description="Maximum distance from the user in km.")
    include_closed: bool = Field(default=False, description="Include closed restaurants. They cannot take orders.")
    limit: int = Field(default=10, ge=1, le=25)


class GetMenuArgs(_Args):
    restaurant_id: str = Field(pattern=r"^R\d{3}$", description="Restaurant id such as R001.")
    max_price: int | None = Field(default=None, ge=0, le=100000)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=600)


class AddToCartArgs(_Args):
    dish_id: str = Field(pattern=r"^D\d{4}$", description="Dish id such as D0001.")
    quantity: int = Field(ge=0, le=20, description="Set the quantity of this dish. 0 removes it.")
    replace_restaurant: bool = Field(default=False, description="Clear the cart first if it holds items from another restaurant.")
    group_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")


class NoArgs(_Args):
    pass


class ViewCartArgs(_Args):
    group_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")


class PreviewOrderArgs(_Args):
    acknowledge_over_budget: bool = Field(default=False, description="Set true only after the user agrees to an order above their default budget.")
    confirm_high_value: bool = Field(default=False, description="Set true only after the user agrees to an order above the high-value threshold.")
    group_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")


class PlaceOrderArgs(_Args):
    confirmation_id: str = Field(min_length=8, max_length=64, description="confirmation_id returned by preview_order.")
    group_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Optional group id for a shared group cart.")


class JoinGroupArgs(_Args):
    invite_code: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Invite code returned by create_group.")


class LeaveGroupArgs(_Args):
    group_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Group id to leave.")


class OrderIdArgs(_Args):
    order_id: str = Field(min_length=8, max_length=64)


ToolFunc = Callable[[ToolContext, Any], dict[str, Any]]


def _profile(ctx: ToolContext) -> dict[str, Any]:
    return get_profile(ctx.conn, ctx.user_id)


def search_restaurants(ctx: ToolContext, args: SearchRestaurantsArgs) -> dict[str, Any]:
    profile = _profile(ctx)
    return catalog.search_restaurants(
        ctx.conn,
        profile,
        speed_kmph=ctx.settings.travel_speed_kmph,
        city=args.city,
        cuisine=args.cuisine,
        veg_only=args.veg_only,
        max_dish_price=args.max_dish_price,
        min_spice=args.min_spice,
        min_rating=args.min_rating,
        max_eta_minutes=args.max_eta_minutes,
        max_distance_km=args.max_distance_km,
        include_closed=args.include_closed,
        limit=args.limit,
    )


def get_menu(ctx: ToolContext, args: GetMenuArgs) -> dict[str, Any]:
    return catalog.get_menu(
        ctx.conn,
        _profile(ctx),
        speed_kmph=ctx.settings.travel_speed_kmph,
        restaurant_id=args.restaurant_id,
        max_price=args.max_price,
        min_spice=args.min_spice,
        max_eta_minutes=args.max_eta_minutes,
    )


def add_to_cart(ctx: ToolContext, args: AddToCartArgs) -> dict[str, Any]:
    if args.group_id is not None:
        return group_service.group_add_to_cart(
            ctx.conn,
            ctx.user_id,
            args.group_id,
            ctx.settings.travel_speed_kmph,
            dish_id=args.dish_id,
            quantity=args.quantity,
            replace_restaurant=args.replace_restaurant,
            now=ctx.clock(),
        )
    return cart_service.add_to_cart(
        ctx.conn,
        ctx.user_id,
        _profile(ctx),
        ctx.settings.travel_speed_kmph,
        dish_id=args.dish_id,
        quantity=args.quantity,
        replace_restaurant=args.replace_restaurant,
        now=ctx.clock(),
    )


def view_cart(ctx: ToolContext, args: ViewCartArgs) -> dict[str, Any]:
    if args.group_id is not None:
        return group_service.group_view_cart(ctx.conn, ctx.user_id, args.group_id, ctx.settings.travel_speed_kmph)
    return cart_service.view_cart(ctx.conn, ctx.user_id, _profile(ctx), ctx.settings.travel_speed_kmph)


def preview_order(ctx: ToolContext, args: PreviewOrderArgs) -> dict[str, Any]:
    if args.group_id is not None:
        return group_service.group_preview_order(
            ctx.conn,
            ctx.user_id,
            args.group_id,
            ctx.settings.travel_speed_kmph,
            high_value_threshold=ctx.settings.high_value_threshold,
            ttl_seconds=ctx.settings.confirmation_ttl_seconds,
            now=ctx.clock(),
            acknowledge_over_budget=args.acknowledge_over_budget,
            confirm_high_value=args.confirm_high_value,
            turn_id=ctx.turn_id,
        )
    return order_service.preview_order(
        ctx.conn,
        ctx.user_id,
        _profile(ctx),
        ctx.settings.travel_speed_kmph,
        high_value_threshold=ctx.settings.high_value_threshold,
        ttl_seconds=ctx.settings.confirmation_ttl_seconds,
        now=ctx.clock(),
        acknowledge_over_budget=args.acknowledge_over_budget,
        confirm_high_value=args.confirm_high_value,
        turn_id=ctx.turn_id,
    )


def place_order(ctx: ToolContext, args: PlaceOrderArgs) -> dict[str, Any]:
    if args.group_id is not None:
        return group_service.group_place_order(
            ctx.conn,
            ctx.user_id,
            args.group_id,
            ctx.settings.travel_speed_kmph,
            ctx.settings.sim_speed,
            confirmation_id=args.confirmation_id,
            now=ctx.clock(),
            turn_id=ctx.turn_id,
        )
    return order_service.place_order(
        ctx.conn,
        ctx.user_id,
        _profile(ctx),
        ctx.settings.travel_speed_kmph,
        ctx.settings.sim_speed,
        confirmation_id=args.confirmation_id,
        now=ctx.clock(),
        turn_id=ctx.turn_id,
    )


def create_group(ctx: ToolContext, args: NoArgs) -> dict[str, Any]:
    return group_service.create_group(ctx.conn, ctx.user_id, ctx.clock())


def join_group(ctx: ToolContext, args: JoinGroupArgs) -> dict[str, Any]:
    return group_service.join_group(ctx.conn, ctx.user_id, args.invite_code, ctx.clock())


def leave_group(ctx: ToolContext, args: LeaveGroupArgs) -> dict[str, Any]:
    return group_service.leave_group(ctx.conn, ctx.user_id, args.group_id, ctx.clock())


def track_order(ctx: ToolContext, args: OrderIdArgs) -> dict[str, Any]:
    return order_service.track_order(ctx.conn, ctx.user_id, args.order_id, ctx.clock(), ctx.settings.sim_speed)


def cancel_order(ctx: ToolContext, args: OrderIdArgs) -> dict[str, Any]:
    return order_service.cancel_order(ctx.conn, ctx.user_id, args.order_id, ctx.clock(), ctx.settings.sim_speed)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[_Args]
    func: ToolFunc


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "search_restaurants",
        "Find open restaurants that have dishes matching the user's diet and allergens and the filters given. "
        "Returns ETA = dish prep time + travel time. Use this before suggesting any restaurant.",
        SearchRestaurantsArgs,
        search_restaurants,
    ),
    ToolSpec(
        "get_menu",
        "List the dishes at one restaurant that the user may eat, with prices, spice levels and ETAs. "
        "Dishes that break the user's diet or allergens are never listed.",
        GetMenuArgs,
        get_menu,
    ),
    ToolSpec(
        "add_to_cart",
        "Set the quantity of one dish in the user's cart. Quantity 0 removes it. "
        "Only one restaurant per cart unless replace_restaurant is true.",
        AddToCartArgs,
        add_to_cart,
    ),
    ToolSpec(
        "view_cart",
        "Show the user's cart: items, subtotal, ETA, and any items that no longer match the profile.",
        ViewCartArgs,
        view_cart,
    ),
    ToolSpec(
        "preview_order",
        "Check the cart against every rule and return the order summary with a confirmation_id. "
        "Show the summary to the user and get their explicit confirmation before calling place_order. "
        "If the status is needs_user_confirmation, ask the user, then call again with the matching flag.",
        PreviewOrderArgs,
        preview_order,
    ),
    ToolSpec(
        "place_order",
        "Place the order using a confirmation_id from preview_order. Only call this after the user has "
        "explicitly confirmed the preview in a later message.",
        PlaceOrderArgs,
        place_order,
    ),
    ToolSpec(
        "track_order",
        "Get the current status and expected delivery time of one of the user's orders.",
        OrderIdArgs,
        track_order,
    ),
    ToolSpec(
        "cancel_order",
        "Cancel one of the user's orders. Allowed only while the status is PLACED or ACCEPTED.",
        OrderIdArgs,
        cancel_order,
    ),
    ToolSpec(
        "create_group",
        "Create a shared group order cart with the caller as host. Returns a plaintext invite_code once.",
        NoArgs,
        create_group,
    ),
    ToolSpec(
        "join_group",
        "Join an existing group order using its invite_code.",
        JoinGroupArgs,
        join_group,
    ),
    ToolSpec(
        "leave_group",
        "Leave a group order. The host cannot leave while other members remain.",
        LeaveGroupArgs,
        leave_group,
    ),
)

TOOLS_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


def call_tool(ctx: ToolContext, name: str, raw_args: dict[str, Any] | None) -> dict[str, Any]:
    spec = TOOLS_BY_NAME.get(name)
    if spec is None:
        return {"ok": False, "error": {"code": "unknown_tool", "message": f"no tool named {name!r}"}}
    try:
        args = spec.args_model.model_validate(raw_args or {})
    except ValidationError as exc:
        problems = [
            {"field": ".".join(str(p) for p in err["loc"]), "problem": err["msg"]} for err in exc.errors()
        ]
        return {
            "ok": False,
            "error": {"code": "invalid_arguments", "message": "invalid arguments", "details": problems},
        }
    try:
        return {"ok": True, "data": spec.func(ctx, args)}
    except ServiceError as exc:
        return {"ok": False, "error": exc.to_dict()}
