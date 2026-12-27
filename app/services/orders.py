"""Order preview, confirmation, placement, tracking and cancellation.

Ordering is a two-step process that code enforces:
1. preview_order checks the cart against every rule, computes subtotal and ETA, and
   returns a single-use confirmation_id bound to the exact cart contents.
   Over-budget and high-value orders also need an explicit acknowledgement flag.
2. place_order consumes that confirmation_id. It fails if the cart changed, the
   confirmation was used or expired, the restaurant is now closed, or the
   confirmation was issued in the same agent turn (the user has not replied yet).

Order status is a deterministic function of time (the "simulator"). No background
worker is needed, and tests can pass in any clock.
"""

from __future__ import annotations

import hashlib
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.db import transaction
from app.errors import ServiceError
from app.services.cart import blocked_lines, cart_lines
from app.services.catalog import get_restaurant, haversine_km, travel_minutes, user_origin

# Simulated lifecycle, in simulated minutes after placement.
ACCEPTED_AFTER_MIN = 1.0
PREPARING_AFTER_MIN = 2.0
MIN_OUT_FOR_DELIVERY_MIN = 3.0

OPEN_STATUSES = ("PLACED", "ACCEPTED")


def _fingerprint(lines: list[sqlite3.Row]) -> str:
    raw = "|".join(f"{line['dish_id']}:{line['quantity']}" for line in sorted(lines, key=lambda l: l["dish_id"]))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _checked_cart(
    conn: sqlite3.Connection, user_id: str, profile: dict[str, Any], speed_kmph: float
) -> tuple[list[sqlite3.Row], sqlite3.Row, int, int]:
    lines = cart_lines(conn, user_id)
    if not lines:
        raise ServiceError("cart_empty", "your cart is empty")
    restaurant = get_restaurant(conn, lines[0]["restaurant_id"])
    if not restaurant["is_open"]:
        raise ServiceError("restaurant_closed", f"{restaurant['name']} is closed and cannot take orders")
    blocked = blocked_lines(lines, profile)
    if blocked:
        raise ServiceError(
            "cart_item_not_allowed",
            "remove these items before ordering: they no longer match your profile",
            blocked_items=blocked,
        )
    origin = user_origin(conn, profile)
    travel = 0
    if origin is not None:
        travel = travel_minutes(haversine_km(origin[0], origin[1], restaurant["lat"], restaurant["lng"]), speed_kmph)
    subtotal = sum(line["price"] * line["quantity"] for line in lines)
    eta = max(line["prep_minutes"] for line in lines) + travel
    return lines, restaurant, subtotal, eta


def _item_views(lines: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [
        {
            "dish_id": line["dish_id"],
            "name": line["name"],
            "quantity": line["quantity"],
            "unit_price": line["price"],
            "line_total": line["price"] * line["quantity"],
        }
        for line in lines
    ]


def preview_order(
    conn: sqlite3.Connection,
    user_id: str,
    profile: dict[str, Any],
    speed_kmph: float,
    *,
    high_value_threshold: int,
    ttl_seconds: int,
    now: datetime,
    acknowledge_over_budget: bool = False,
    confirm_high_value: bool = False,
    turn_id: str | None = None,
) -> dict[str, Any]:
    lines, restaurant, subtotal, eta = _checked_cart(conn, user_id, profile, speed_kmph)
    budget = profile["default_budget"]

    reasons: list[str] = []
    if subtotal > budget and not acknowledge_over_budget:
        reasons.append("over_budget")
    if subtotal > high_value_threshold and not confirm_high_value:
        reasons.append("high_value_order")

    base = {
        "restaurant": {"id": restaurant["id"], "name": restaurant["name"]},
        "items": _item_views(lines),
        "subtotal": subtotal,
        "eta_minutes": eta,
        "default_budget": budget,
        "high_value_threshold": high_value_threshold,
    }
    if reasons:
        return {
            **base,
            "status": "needs_user_confirmation",
            "reasons": reasons,
            "message": (
                "Ask the user to confirm before continuing. "
                "over_budget: the order is above their default budget. "
                "high_value_order: the order is above the high-value threshold."
            ),
        }

    confirmation_id = str(uuid.uuid4())
    expires_at = now + timedelta(seconds=ttl_seconds)
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO confirmations (id, user_id, cart_fingerprint, subtotal, eta_minutes,
                                       restaurant_id, created_at, expires_at, turn_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                confirmation_id,
                user_id,
                _fingerprint(lines),
                subtotal,
                eta,
                restaurant["id"],
                now.isoformat(),
                expires_at.isoformat(),
                turn_id,
            ),
        )
    return {
        **base,
        "status": "ready",
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "over_budget": subtotal > budget,
        "high_value": subtotal > high_value_threshold,
    }


def place_order(
    conn: sqlite3.Connection,
    user_id: str,
    profile: dict[str, Any],
    speed_kmph: float,
    sim_speed: float,
    *,
    confirmation_id: str,
    now: datetime,
    turn_id: str | None = None,
) -> dict[str, Any]:
    with transaction(conn):
        row = conn.execute(
            "SELECT * FROM confirmations WHERE id = ? AND user_id = ?", (confirmation_id, user_id)
        ).fetchone()
        if row is None or row["group_id"] is not None:
            raise ServiceError("confirmation_invalid", "confirmation_id is not valid for this account")
        if row["used_at"] is not None:
            raise ServiceError("confirmation_already_used", "this order was already placed")
        if now > datetime.fromisoformat(row["expires_at"]):
            raise ServiceError("confirmation_expired", "this confirmation expired; preview the order again")
        if turn_id is not None and row["turn_id"] == turn_id:
            raise ServiceError(
                "confirmation_same_turn",
                "the user has not confirmed yet; show the preview and ask them to confirm first",
            )

        lines, restaurant, subtotal, eta = _checked_cart(conn, user_id, profile, speed_kmph)
        if _fingerprint(lines) != row["cart_fingerprint"]:
            raise ServiceError(
                "cart_changed_since_preview", "the cart changed after the preview; preview the order again"
            )

        consumed = conn.execute(
            "UPDATE confirmations SET used_at = ? WHERE id = ? AND used_at IS NULL",
            (now.isoformat(), confirmation_id),
        ).rowcount
        if consumed != 1:
            raise ServiceError("confirmation_already_used", "this order was already placed")

        order_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO orders (id, user_id, restaurant_id, subtotal, eta_minutes, placed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (order_id, user_id, restaurant["id"], subtotal, eta, now.isoformat()),
        )
        conn.executemany(
            """
            INSERT INTO order_items (order_id, dish_id, dish_name, unit_price, quantity, prep_minutes, allergens)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    order_id,
                    line["dish_id"],
                    line["name"],
                    line["price"],
                    line["quantity"],
                    line["prep_minutes"],
                    line["allergens"],
                )
                for line in lines
            ],
        )
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM carts WHERE user_id = ?", (user_id,))
    return order_view(conn, user_id, order_id, now, sim_speed)


def _load_order(conn: sqlite3.Connection, user_id: str, order_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise ServiceError("order_not_found", "order not found")
    if row["group_id"] is None:
        if row["user_id"] != user_id:
            raise ServiceError("order_not_found", "order not found")
        return row
    # Group order: visible to the host/owner and any current group member; others get not_found.
    if row["user_id"] == user_id:
        return row
    member = conn.execute(
        "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
        (row["group_id"], user_id),
    ).fetchone()
    if member is None:
        raise ServiceError("not_found", "order not found")
    return row


def order_status(order: sqlite3.Row, items: list[sqlite3.Row], now: datetime, sim_speed: float) -> str:
    if order["cancelled_at"] is not None:
        return "CANCELLED"
    placed = datetime.fromisoformat(order["placed_at"])
    elapsed = (now - placed).total_seconds() / 60.0 * sim_speed
    out_at = max(max((i["prep_minutes"] for i in items), default=0), MIN_OUT_FOR_DELIVERY_MIN)
    delivered_at = max(float(order["eta_minutes"]), out_at + 1.0)
    if elapsed >= delivered_at:
        return "DELIVERED"
    if elapsed >= out_at:
        return "OUT_FOR_DELIVERY"
    if elapsed >= PREPARING_AFTER_MIN:
        return "PREPARING"
    if elapsed >= ACCEPTED_AFTER_MIN:
        return "ACCEPTED"
    return "PLACED"


def order_view(conn: sqlite3.Connection, user_id: str, order_id: str, now: datetime, sim_speed: float) -> dict[str, Any]:
    order = _load_order(conn, user_id, order_id)
    items = conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY dish_id", (order_id,)).fetchall()
    restaurant = get_restaurant(conn, order["restaurant_id"])
    placed = datetime.fromisoformat(order["placed_at"])
    expected = placed + timedelta(minutes=order["eta_minutes"] / sim_speed)
    view: dict[str, Any] = {
        "order_id": order["id"],
        "status": order_status(order, items, now, sim_speed),
        "restaurant": {"id": restaurant["id"], "name": restaurant["name"]},
        "items": [
            {
                "dish_id": i["dish_id"],
                "name": i["dish_name"],
                "quantity": i["quantity"],
                "unit_price": i["unit_price"],
                "line_total": i["unit_price"] * i["quantity"],
            }
            for i in items
        ],
        "subtotal": order["subtotal"],
        "eta_minutes": order["eta_minutes"],
        "placed_at": order["placed_at"],
        "expected_delivery_at": expected.isoformat(),
        "cancelled_at": order["cancelled_at"],
    }
    if order["group_id"] is not None:
        view["group_id"] = order["group_id"]
        view["placed_by_user_id"] = order["placed_by_user_id"]
    return view


def track_order(conn: sqlite3.Connection, user_id: str, order_id: str, now: datetime, sim_speed: float) -> dict[str, Any]:
    return order_view(conn, user_id, order_id, now, sim_speed)


def cancel_order(conn: sqlite3.Connection, user_id: str, order_id: str, now: datetime, sim_speed: float) -> dict[str, Any]:
    with transaction(conn):
        order = _load_order(conn, user_id, order_id)
        if order["group_id"] is not None and order["placed_by_user_id"] != user_id:
            raise ServiceError("not_host", "only the group host who placed this order can cancel it")
        items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
        status = order_status(order, items, now, sim_speed)
        if status == "CANCELLED":
            return order_view(conn, user_id, order_id, now, sim_speed)
        if status not in OPEN_STATUSES:
            raise ServiceError(
                "cannot_cancel",
                f"orders can only be cancelled before preparation starts; this one is {status}",
                status=status,
            )
        conn.execute("UPDATE orders SET cancelled_at = ? WHERE id = ?", (now.isoformat(), order_id))
    return order_view(conn, user_id, order_id, now, sim_speed)
