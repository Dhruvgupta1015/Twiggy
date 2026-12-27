"""Typed Pydantic output schemas for the eight Twiggy MCP tools.

Each tool returns the standard call_tool() envelope:
- Success: {"ok": True, "data": <ToolData>}
- Error:   {"ok": False, "error": {"code": str, "message": str, "details"?: ...}}

Models are kept flat (optional data/error fields) so mcp==2.4.0 emits a formal
outputSchema in tools/list without wrapping structuredContent inside {"result": ...}.
Field names and types match app/services/*.py and app/db.py exactly.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class ToolError(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | list[dict[str, Any]] | None = None


class DishSummary(BaseModel):
    id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class RestaurantPublic(BaseModel):
    """Public restaurant representation (deliberately omits description)."""

    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str


class RestaurantSearchEntry(RestaurantPublic):
    distance_km: float
    travel_minutes: int
    matching_dishes: int
    best_eta_minutes: int
    cheapest_match: DishSummary


class SearchRestaurantsData(BaseModel):
    city: str
    count: int
    restaurants: list[RestaurantSearchEntry]


class GetMenuData(BaseModel):
    restaurant: RestaurantPublic
    travel_minutes: int
    hidden_by_diet: int
    hidden_by_allergen: int
    count: int
    dishes: list[DishSummary]


class CartItem(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    added_by_user_id: str | None = None


class CartRestaurant(BaseModel):
    id: str
    name: str
    is_open: bool


class BlockedItem(BaseModel):
    dish_id: str
    name: str
    reason: str
    member_user_ids: list[str] | None = None


class CartData(BaseModel):
    items: list[CartItem]
    subtotal: int
    default_budget: int
    over_budget: bool
    restaurant: CartRestaurant | None = None
    eta_minutes: int | None = None
    blocked_items: list[BlockedItem] | None = None
    # Group cart fields (present when group_id is provided)
    group_id: str | None = None
    host_user_id: str | None = None
    members: list[str] | None = None


class OrderRestaurant(BaseModel):
    id: str
    name: str


class PreviewOrderData(BaseModel):
    group_id: str | None = None
    restaurant: OrderRestaurant
    items: list[CartItem]
    subtotal: int
    eta_minutes: int
    default_budget: int
    high_value_threshold: int
    status: Literal["ready", "needs_user_confirmation"]
    # Present when status == "ready"
    confirmation_id: str | None = None
    expires_at: str | None = None
    over_budget: bool | None = None
    high_value: bool | None = None
    # Present when status == "needs_user_confirmation"
    reasons: list[Literal["over_budget", "high_value_order"]] | None = None
    message: str | None = None


class OrderData(BaseModel):
    order_id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    restaurant: OrderRestaurant
    items: list[CartItem]
    subtotal: int
    eta_minutes: int
    placed_at: str
    expected_delivery_at: str
    cancelled_at: str | None = None
    group_id: str | None = None
    placed_by_user_id: str | None = None


class CreateGroupData(BaseModel):
    group_id: str
    invite_code: str
    host_user_id: str
    restaurant_id: str | None = None
    members: list[str]
    created_at: str


class GroupSummaryData(BaseModel):
    group_id: str
    host_user_id: str
    restaurant_id: str | None = None
    members: list[str]
    created_at: str


class LeaveGroupData(BaseModel):
    group_id: str
    left: bool
    group_deleted: bool


class SearchRestaurantsOutput(BaseModel):
    ok: bool
    data: SearchRestaurantsData | None = None
    error: ToolError | None = None


class GetMenuOutput(BaseModel):
    ok: bool
    data: GetMenuData | None = None
    error: ToolError | None = None


class CartOutput(BaseModel):
    ok: bool
    data: CartData | None = None
    error: ToolError | None = None


class PreviewOrderOutput(BaseModel):
    ok: bool
    data: PreviewOrderData | None = None
    error: ToolError | None = None


class OrderOutput(BaseModel):
    ok: bool
    data: OrderData | None = None
    error: ToolError | None = None


class CreateGroupOutput(BaseModel):
    ok: bool
    data: CreateGroupData | None = None
    error: ToolError | None = None


class JoinGroupOutput(BaseModel):
    ok: bool
    data: GroupSummaryData | None = None
    error: ToolError | None = None


class LeaveGroupOutput(BaseModel):
    ok: bool
    data: LeaveGroupData | None = None
    error: ToolError | None = None
