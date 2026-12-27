"""Shared group-ordering service (Phase 1: data & rules only, no MCP/REST routes yet).

Security and authorisation rules (enforced in code):
- Every operation verifies membership first inside the database connection/transaction.
- Non-members receive the exact same `not_found` error as an unknown `group_id` so group IDs
  cannot be probed.
- Invite codes are random (16 bytes urlsafe); only their SHA-256 hash is stored in
  `groups.code_hash`, and the plaintext code is returned once from `create_group`.
- Only `host_user_id` may call `group_place_order`; other members receive `not_host` (403).
- Host cannot leave while other members remain (`host_cannot_leave`, 409).
- Budget and high-value confirmation thresholds use the host's `default_budget`.
- Confirmations are bound to `group_id` and `cart_fingerprint`; personal confirmations cannot
  place group orders and group confirmations cannot place personal orders.
"""

from __future__ import annotations

import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from app.db import transaction
from app.errors import ServiceError
from app.security import hash_token
from app.services.auth import get_profile
from app.services.cart import BLOCK_MESSAGES
from app.services.catalog import (
    dish_block_reason,
    get_dish,
    get_restaurant,
    haversine_km,
    rules_for,
    travel_minutes,
    user_origin,
)
from app.services.orders import _fingerprint, order_view


def _new_invite_code() -> str:
    return secrets.token_urlsafe(16)


def _hash_code(code: str) -> str:
    return hash_token(code.strip())


def _require_member(conn: sqlite3.Connection, group_id: str, user_id: str) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT g.*
        FROM groups g
        JOIN group_members gm ON gm.group_id = g.id
        WHERE g.id = ? AND gm.user_id = ?
        """,
        (group_id, user_id),
    ).fetchone()
    if row is None:
        raise ServiceError("not_found", "group not found")
    return row


def _group_cart_lines(conn: sqlite3.Connection, group_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT d.id AS dish_id, d.name, d.price, d.prep_minutes, d.veg_type, d.jain_friendly,
               d.allergens, gci.quantity, gci.added_by_user_id,
               r.id AS restaurant_id, r.name AS restaurant_name, r.is_open, r.lat, r.lng
        FROM group_cart_items gci
        JOIN dishes d ON d.id = gci.dish_id
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE gci.group_id = ?
        ORDER BY d.id
        """,
        (group_id,),
    ).fetchall()


def _group_members(conn: sqlite3.Connection, group_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT user_id FROM group_members WHERE group_id = ? ORDER BY joined_at, user_id",
        (group_id,),
    ).fetchall()
    return [r["user_id"] for r in rows]


def _group_summary(group: sqlite3.Row, members: list[str]) -> dict[str, Any]:
    return {
        "group_id": group["id"],
        "host_user_id": group["host_user_id"],
        "restaurant_id": group["restaurant_id"],
        "members": members,
        "created_at": group["created_at"],
    }


def _group_blocked_items(
    conn: sqlite3.Connection, group_id: str, lines: list[sqlite3.Row]
) -> list[dict[str, Any]]:
    """Return every cart line blocked by any current member's diet or allergen profile.

    Details carry member `user_id` values only (never emails or names).
    """
    member_ids = _group_members(conn, group_id)
    member_rules = [(uid, rules_for(get_profile(conn, uid))) for uid in member_ids]
    blocked: list[dict[str, Any]] = []
    for line in lines:
        blocked_uids: list[str] = []
        reasons: list[str] = []
        for uid, rules in member_rules:
            reason = dish_block_reason(line, rules)
            if reason:
                blocked_uids.append(uid)
                if reason not in reasons:
                    reasons.append(reason)
        if blocked_uids:
            blocked.append(
                {
                    "dish_id": line["dish_id"],
                    "name": line["name"],
                    "reason": ", ".join(reasons),
                    "member_user_ids": blocked_uids,
                }
            )
    return blocked


def _checked_group_cart(
    conn: sqlite3.Connection, group: sqlite3.Row, speed_kmph: float
) -> tuple[list[sqlite3.Row], sqlite3.Row, dict[str, Any], int, int]:
    lines = _group_cart_lines(conn, group["id"])
    if not lines:
        raise ServiceError("cart_empty", "the group cart is empty")
    restaurant = get_restaurant(conn, lines[0]["restaurant_id"])
    if not restaurant["is_open"]:
        raise ServiceError("restaurant_closed", f"{restaurant['name']} is closed and cannot take orders")
    blocked = _group_blocked_items(conn, group["id"], lines)
    if blocked:
        raise ServiceError(
            "group_dish_blocked",
            "remove dishes blocked by a member's diet or allergen profile before ordering",
            blocked_items=blocked,
        )
    host_profile = get_profile(conn, group["host_user_id"])
    origin = user_origin(conn, host_profile)
    travel = 0
    if origin is not None:
        travel = travel_minutes(haversine_km(origin[0], origin[1], restaurant["lat"], restaurant["lng"]), speed_kmph)
    subtotal = sum(line["price"] * line["quantity"] for line in lines)
    eta = max(line["prep_minutes"] for line in lines) + travel
    return lines, restaurant, host_profile, subtotal, eta


def _item_views(lines: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [
        {
            "dish_id": line["dish_id"],
            "name": line["name"],
            "quantity": line["quantity"],
            "unit_price": line["price"],
            "line_total": line["price"] * line["quantity"],
            "added_by_user_id": line["added_by_user_id"],
        }
        for line in lines
    ]


def create_group(conn: sqlite3.Connection, user_id: str, now: datetime) -> dict[str, Any]:
    """Create a group with the caller as host. Returns plaintext `invite_code` once."""
    group_id = str(uuid.uuid4())
    invite_code = _new_invite_code()
    ts = now.isoformat()
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO groups (id, host_user_id, code_hash, restaurant_id, created_at)
            VALUES (?, ?, ?, NULL, ?)
            """,
            (group_id, user_id, _hash_code(invite_code), ts),
        )
        conn.execute(
            "INSERT INTO group_members (group_id, user_id, joined_at) VALUES (?, ?, ?)",
            (group_id, user_id, ts),
        )
    return {
        "group_id": group_id,
        "invite_code": invite_code,
        "host_user_id": user_id,
        "restaurant_id": None,
        "members": [user_id],
        "created_at": ts,
    }


def join_group(conn: sqlite3.Connection, user_id: str, invite_code: str, now: datetime) -> dict[str, Any]:
    """Join a group using its plaintext invite code. Unknown codes return `not_found`."""
    if not invite_code or not invite_code.strip():
        raise ServiceError("not_found", "group not found")
    code_hash = _hash_code(invite_code)
    with transaction(conn):
        group = conn.execute("SELECT * FROM groups WHERE code_hash = ?", (code_hash,)).fetchone()
        if group is None:
            raise ServiceError("not_found", "group not found")
        conn.execute(
            """
            INSERT OR IGNORE INTO group_members (group_id, user_id, joined_at)
            VALUES (?, ?, ?)
            """,
            (group["id"], user_id, now.isoformat()),
        )
        members = _group_members(conn, group["id"])
    return _group_summary(group, members)


def leave_group(conn: sqlite3.Connection, user_id: str, group_id: str, now: datetime) -> dict[str, Any]:
    """Leave a group. Host cannot leave while other members remain (`host_cannot_leave`)."""
    del now  # kept for uniform service signature
    with transaction(conn):
        group = _require_member(conn, group_id, user_id)
        if group["host_user_id"] == user_id:
            others = conn.execute(
                "SELECT COUNT(*) AS n FROM group_members WHERE group_id = ? AND user_id != ?",
                (group_id, user_id),
            ).fetchone()["n"]
            if others > 0:
                raise ServiceError(
                    "host_cannot_leave",
                    "the host cannot leave while other members remain in the group",
                )
            conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
            return {"group_id": group_id, "left": True, "group_deleted": True}
        conn.execute("DELETE FROM group_members WHERE group_id = ? AND user_id = ?", (group_id, user_id))
    return {"group_id": group_id, "left": True, "group_deleted": False}


def group_view_cart(
    conn: sqlite3.Connection, user_id: str, group_id: str, speed_kmph: float
) -> dict[str, Any]:
    """Return the shared group cart. Non-members receive `not_found`."""
    group = _require_member(conn, group_id, user_id)
    lines = _group_cart_lines(conn, group_id)
    host_profile = get_profile(conn, group["host_user_id"])
    budget = host_profile["default_budget"]
    items = _item_views(lines)
    subtotal = sum(i["line_total"] for i in items)
    result: dict[str, Any] = {
        "group_id": group_id,
        "host_user_id": group["host_user_id"],
        "members": _group_members(conn, group_id),
        "items": items,
        "subtotal": subtotal,
        "default_budget": budget,
        "over_budget": subtotal > budget,
        "restaurant": None,
        "eta_minutes": None,
        "blocked_items": _group_blocked_items(conn, group_id, lines),
    }
    if lines:
        restaurant = get_restaurant(conn, lines[0]["restaurant_id"])
        origin = user_origin(conn, host_profile)
        travel = 0
        if origin is not None:
            travel = travel_minutes(
                haversine_km(origin[0], origin[1], restaurant["lat"], restaurant["lng"]), speed_kmph
            )
        result["restaurant"] = {
            "id": restaurant["id"],
            "name": restaurant["name"],
            "is_open": bool(restaurant["is_open"]),
        }
        result["eta_minutes"] = max(line["prep_minutes"] for line in lines) + travel
    return result


def group_add_to_cart(
    conn: sqlite3.Connection,
    user_id: str,
    group_id: str,
    speed_kmph: float,
    *,
    dish_id: str,
    quantity: int,
    replace_restaurant: bool = False,
    now: datetime,
) -> dict[str, Any]:
    """Set a dish quantity in the shared group cart (quantity 0 removes caller's own line)."""
    del now  # kept for uniform service signature
    with transaction(conn):
        group = _require_member(conn, group_id, user_id)
        dish = get_dish(conn, dish_id)

        if quantity == 0:
            existing = conn.execute(
                "SELECT added_by_user_id FROM group_cart_items WHERE group_id = ? AND dish_id = ?",
                (group_id, dish_id),
            ).fetchone()
            if existing is not None and existing["added_by_user_id"] != user_id:
                raise ServiceError("not_item_owner", "you can only remove items that you added")
            conn.execute(
                "DELETE FROM group_cart_items WHERE group_id = ? AND dish_id = ?",
                (group_id, dish_id),
            )
            remaining = conn.execute(
                "SELECT COUNT(*) AS n FROM group_cart_items WHERE group_id = ?",
                (group_id,),
            ).fetchone()["n"]
            if remaining == 0:
                conn.execute("UPDATE groups SET restaurant_id = NULL WHERE id = ?", (group_id,))
        else:
            restaurant = get_restaurant(conn, dish["restaurant_id"])
            if not restaurant["is_open"]:
                raise ServiceError("restaurant_closed", f"{restaurant['name']} is closed right now")
            caller_profile = get_profile(conn, user_id)
            reason = dish_block_reason(dish, rules_for(caller_profile))
            if reason:
                raise ServiceError(
                    "dish_not_allowed",
                    f"{dish['name']} cannot be added: {BLOCK_MESSAGES[reason]}",
                    reason=reason,
                    dish_id=dish_id,
                )

            current_rest = group["restaurant_id"]
            if current_rest is not None and current_rest != dish["restaurant_id"]:
                if not replace_restaurant:
                    current_name = get_restaurant(conn, current_rest)["name"]
                    raise ServiceError(
                        "cart_has_other_restaurant",
                        f"the group cart has items from {current_name}; "
                        "set replace_restaurant to true to start a new cart",
                        current_restaurant_id=current_rest,
                    )
                if group["host_user_id"] != user_id:
                    raise ServiceError("not_host", "only the group host can replace the restaurant")
                conn.execute("DELETE FROM group_cart_items WHERE group_id = ?", (group_id,))

            existing = conn.execute(
                "SELECT added_by_user_id FROM group_cart_items WHERE group_id = ? AND dish_id = ?",
                (group_id, dish_id),
            ).fetchone()
            if existing is not None and existing["added_by_user_id"] != user_id:
                raise ServiceError("not_item_owner", "you can only change items that you added")

            conn.execute(
                """
                INSERT INTO group_cart_items (group_id, dish_id, quantity, added_by_user_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(group_id, dish_id) DO UPDATE SET quantity = excluded.quantity
                """,
                (group_id, dish_id, quantity, user_id),
            )
            conn.execute(
                "UPDATE groups SET restaurant_id = ? WHERE id = ?",
                (dish["restaurant_id"], group_id),
            )
    return group_view_cart(conn, user_id, group_id, speed_kmph)


def group_remove(
    conn: sqlite3.Connection,
    user_id: str,
    group_id: str,
    speed_kmph: float,
    *,
    dish_id: str,
    now: datetime,
) -> dict[str, Any]:
    """Remove a dish previously added by the caller from the group cart."""
    return group_add_to_cart(
        conn,
        user_id,
        group_id,
        speed_kmph,
        dish_id=dish_id,
        quantity=0,
        replace_restaurant=False,
        now=now,
    )


def group_preview_order(
    conn: sqlite3.Connection,
    user_id: str,
    group_id: str,
    speed_kmph: float,
    *,
    high_value_threshold: int,
    ttl_seconds: int,
    now: datetime,
    acknowledge_over_budget: bool = False,
    confirm_high_value: bool = False,
    turn_id: str | None = None,
) -> dict[str, Any]:
    """Validate the group cart against the host's budget and issue a group-bound confirmation."""
    group = _require_member(conn, group_id, user_id)
    lines, restaurant, host_profile, subtotal, eta = _checked_group_cart(conn, group, speed_kmph)
    budget = host_profile["default_budget"]

    reasons: list[str] = []
    if subtotal > budget and not acknowledge_over_budget:
        reasons.append("over_budget")
    if subtotal > high_value_threshold and not confirm_high_value:
        reasons.append("high_value_order")

    base = {
        "group_id": group_id,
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
                "Ask the host to confirm before continuing. "
                "over_budget: the order is above the host's default budget. "
                "high_value_order: the order is above the high-value threshold."
            ),
        }

    confirmation_id = str(uuid.uuid4())
    expires_at = now + timedelta(seconds=ttl_seconds)
    with transaction(conn):
        conn.execute(
            """
            INSERT INTO confirmations (id, user_id, cart_fingerprint, subtotal, eta_minutes,
                                       restaurant_id, created_at, expires_at, turn_id, group_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                group_id,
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


def group_place_order(
    conn: sqlite3.Connection,
    user_id: str,
    group_id: str,
    speed_kmph: float,
    sim_speed: float,
    *,
    confirmation_id: str,
    now: datetime,
    turn_id: str | None = None,
) -> dict[str, Any]:
    """Place a group order atomically. Only the group host may call this (`not_host`, 403)."""
    with transaction(conn):
        group = _require_member(conn, group_id, user_id)
        if group["host_user_id"] != user_id:
            raise ServiceError("not_host", "only the group host can place the order")

        row = conn.execute(
            "SELECT * FROM confirmations WHERE id = ? AND user_id = ? AND group_id = ?",
            (confirmation_id, user_id, group_id),
        ).fetchone()
        if row is None:
            raise ServiceError("confirmation_invalid", "confirmation_id is not valid for this group")
        if row["used_at"] is not None:
            raise ServiceError("confirmation_already_used", "this order was already placed")
        if now > datetime.fromisoformat(row["expires_at"]):
            raise ServiceError("confirmation_expired", "this confirmation expired; preview the order again")
        if turn_id is not None and row["turn_id"] == turn_id:
            raise ServiceError(
                "confirmation_same_turn",
                "the host has not confirmed yet; show the preview and ask them to confirm first",
            )

        lines, restaurant, _host_profile, subtotal, eta = _checked_group_cart(conn, group, speed_kmph)
        if _fingerprint(lines) != row["cart_fingerprint"]:
            raise ServiceError(
                "cart_changed_since_preview",
                "the group cart changed after the preview; preview the order again",
            )

        consumed = conn.execute(
            "UPDATE confirmations SET used_at = ? WHERE id = ? AND used_at IS NULL AND group_id = ?",
            (now.isoformat(), confirmation_id, group_id),
        ).rowcount
        if consumed != 1:
            raise ServiceError("confirmation_already_used", "this order was already placed")

        order_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO orders (id, user_id, restaurant_id, subtotal, eta_minutes, placed_at,
                                group_id, placed_by_user_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (order_id, group["host_user_id"], restaurant["id"], subtotal, eta, now.isoformat(), group_id, user_id),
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
        conn.execute("DELETE FROM group_cart_items WHERE group_id = ?", (group_id,))
        conn.execute("UPDATE groups SET restaurant_id = NULL WHERE id = ?", (group_id,))

    view = order_view(conn, group["host_user_id"], order_id, now, sim_speed)
    view["group_id"] = group_id
    view["placed_by_user_id"] = user_id
    return view
