"""Per-user shopping cart. One cart holds dishes from one restaurant at a time."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from app.db import transaction
from app.errors import ServiceError
from app.services.catalog import (
    dish_block_reason,
    get_dish,
    get_restaurant,
    rules_for,
    travel_minutes,
    user_origin,
    haversine_km,
)

BLOCK_MESSAGES = {
    "allergen": "this dish contains an allergen on your profile",
    "diet": "this dish does not match your diet on your profile",
}


def cart_lines(conn: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT d.id AS dish_id, d.name, d.price, d.prep_minutes, d.veg_type, d.jain_friendly,
               d.allergens, ci.quantity, r.id AS restaurant_id, r.name AS restaurant_name,
               r.is_open, r.lat, r.lng
        FROM cart_items ci
        JOIN dishes d ON d.id = ci.dish_id
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE ci.user_id = ?
        ORDER BY d.id
        """,
        (user_id,),
    ).fetchall()


def blocked_lines(lines: list[sqlite3.Row], profile: dict[str, Any]) -> list[dict[str, Any]]:
    rules = rules_for(profile)
    blocked = []
    for line in lines:
        reason = dish_block_reason(line, rules)
        if reason:
            blocked.append({"dish_id": line["dish_id"], "name": line["name"], "reason": reason})
    return blocked


def _cart_restaurant(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT r.id, r.name FROM cart_items ci
        JOIN dishes d ON d.id = ci.dish_id
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE ci.user_id = ? LIMIT 1
        """,
        (user_id,),
    ).fetchone()


def view_cart(conn: sqlite3.Connection, user_id: str, profile: dict[str, Any], speed_kmph: float) -> dict[str, Any]:
    lines = cart_lines(conn, user_id)
    budget = profile["default_budget"]
    items = [
        {
            "dish_id": line["dish_id"],
            "name": line["name"],
            "quantity": line["quantity"],
            "unit_price": line["price"],
            "line_total": line["price"] * line["quantity"],
        }
        for line in lines
    ]
    subtotal = sum(i["line_total"] for i in items)
    result: dict[str, Any] = {
        "items": items,
        "subtotal": subtotal,
        "default_budget": budget,
        "over_budget": subtotal > budget,
        "restaurant": None,
        "eta_minutes": None,
        "blocked_items": blocked_lines(lines, profile),
    }
    if lines:
        first = lines[0]
        restaurant = get_restaurant(conn, first["restaurant_id"])
        origin = user_origin(conn, profile)
        travel = 0
        if origin is not None:
            travel = travel_minutes(haversine_km(origin[0], origin[1], restaurant["lat"], restaurant["lng"]), speed_kmph)
        result["restaurant"] = {"id": restaurant["id"], "name": restaurant["name"], "is_open": bool(restaurant["is_open"])}
        result["eta_minutes"] = max(line["prep_minutes"] for line in lines) + travel
    return result


def add_to_cart(
    conn: sqlite3.Connection,
    user_id: str,
    profile: dict[str, Any],
    speed_kmph: float,
    *,
    dish_id: str,
    quantity: int,
    replace_restaurant: bool,
    now: datetime,
) -> dict[str, Any]:
    """Set the quantity of one dish in the cart. quantity 0 removes it."""
    dish = get_dish(conn, dish_id)
    if quantity > 0:
        restaurant = get_restaurant(conn, dish["restaurant_id"])
        if not restaurant["is_open"]:
            raise ServiceError("restaurant_closed", f"{restaurant['name']} is closed right now")
        reason = dish_block_reason(dish, rules_for(profile))
        if reason:
            raise ServiceError(
                "dish_not_allowed",
                f"{dish['name']} cannot be added: {BLOCK_MESSAGES[reason]}",
                reason=reason,
                dish_id=dish_id,
            )

    with transaction(conn):
        if quantity == 0:
            conn.execute("DELETE FROM cart_items WHERE user_id = ? AND dish_id = ?", (user_id, dish_id))
            remaining = conn.execute(
                "SELECT COUNT(*) AS n FROM cart_items WHERE user_id = ?", (user_id,)
            ).fetchone()["n"]
            if remaining == 0:
                conn.execute("DELETE FROM carts WHERE user_id = ?", (user_id,))
        else:
            current = _cart_restaurant(conn, user_id)
            if current is not None and current["id"] != dish["restaurant_id"]:
                if not replace_restaurant:
                    raise ServiceError(
                        "cart_has_other_restaurant",
                        f"your cart has items from {current['name']}; "
                        "set replace_restaurant to true to start a new cart",
                        current_restaurant_id=current["id"],
                    )
                conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            conn.execute(
                """
                INSERT INTO cart_items (user_id, dish_id, quantity) VALUES (?, ?, ?)
                ON CONFLICT(user_id, dish_id) DO UPDATE SET quantity = excluded.quantity
                """,
                (user_id, dish_id, quantity),
            )
            conn.execute(
                """
                INSERT INTO carts (user_id, updated_at) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET updated_at = excluded.updated_at
                """,
                (user_id, now.isoformat()),
            )
    return view_cart(conn, user_id, profile, speed_kmph)
