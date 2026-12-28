"""Restaurant search, menus and the rules that decide what a user may order.

Business rules (enforced here, in code, not in the LLM prompt):
- diet:     veg -> veg dishes; jain -> veg and jain_friendly; eggetarian -> veg or egg;
            nonveg -> any dish.
- allergen: any dish containing one of the user's allergens is never shown and can never
            be added to a cart.
- ETA:      dish prep_minutes + travel minutes, where travel = haversine distance from the
            user's location at the configured average city speed.
- Closed restaurants are hidden from search by default and can never take an order.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.errors import ServiceError

EARTH_RADIUS_KM = 6371.0


def known_cities(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT DISTINCT city FROM restaurants ORDER BY city").fetchall()
    return [r["city"] for r in rows]


def canonical_city(conn: sqlite3.Connection, city: str) -> str | None:
    row = conn.execute(
        "SELECT city FROM restaurants WHERE lower(city) = lower(?) LIMIT 1", (city.strip(),)
    ).fetchone()
    return row["city"] if row else None


def city_exists(conn: sqlite3.Connection, city: str) -> bool:
    return canonical_city(conn, city) is not None


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float, speed_kmph: float) -> int:
    if speed_kmph <= 0:
        raise ValueError("speed must be positive")
    return int(math.ceil(distance_km / speed_kmph * 60))


def city_centre(conn: sqlite3.Connection, city: str) -> tuple[float, float] | None:
    row = conn.execute(
        "SELECT AVG(lat) AS lat, AVG(lng) AS lng FROM restaurants WHERE city = ?", (city,)
    ).fetchone()
    if row is None or row["lat"] is None:
        return None
    return float(row["lat"]), float(row["lng"])


def user_origin(conn: sqlite3.Connection, profile: dict[str, Any]) -> tuple[float, float] | None:
    """The user's location: explicit coordinates if set, otherwise the centre of their city."""
    if profile.get("lat") is not None and profile.get("lng") is not None:
        return float(profile["lat"]), float(profile["lng"])
    if profile.get("city"):
        return city_centre(conn, profile["city"])
    return None


@dataclass(frozen=True)
class DietRules:
    diet: str
    allergens: frozenset[str]


def dish_block_reason(dish: sqlite3.Row | dict[str, Any], rules: DietRules) -> str | None:
    """Return 'allergen', 'diet', or None when the dish is allowed for this user."""
    allergens = dish["allergens"]
    dish_allergens = json.loads(allergens) if isinstance(allergens, str) else list(allergens)
    if rules.allergens.intersection(a.lower() for a in dish_allergens):
        return "allergen"
    veg_type = dish["veg_type"]
    if rules.diet == "veg" and veg_type != "veg":
        return "diet"
    if rules.diet == "jain" and not (veg_type == "veg" and dish["jain_friendly"]):
        return "diet"
    if rules.diet == "eggetarian" and veg_type not in ("veg", "egg"):
        return "diet"
    return None


def rules_for(profile: dict[str, Any]) -> DietRules:
    return DietRules(diet=profile["diet"], allergens=frozenset(profile.get("allergens", [])))


def _restaurant_public(row: sqlite3.Row) -> dict[str, Any]:
    # The restaurant description is deliberately not returned. It is free text that
    # some restaurants use for prompt injection, so it never reaches the LLM.
    return {
        "id": row["id"],
        "name": row["name"],
        "city": row["city"],
        "cuisine": row["cuisine"],
        "rating": row["rating"],
        "price_band": row["price_band"],
        "is_open": bool(row["is_open"]),
        "open_hours": row["open_hours"],
    }


def get_restaurant(conn: sqlite3.Connection, restaurant_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
    if row is None:
        raise ServiceError("restaurant_not_found", f"restaurant {restaurant_id} not found")
    return row


def get_dish(conn: sqlite3.Connection, dish_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM dishes WHERE id = ?", (dish_id,)).fetchone()
    if row is None:
        raise ServiceError("dish_not_found", f"dish {dish_id} not found")
    return row


def search_restaurants(
    conn: sqlite3.Connection,
    profile: dict[str, Any],
    *,
    speed_kmph: float,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_dish_price: int | None = None,
    min_spice: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    max_distance_km: float | None = None,
    include_closed: bool = False,
    limit: int = 10,
) -> dict[str, Any]:
    target_city_raw = city or profile.get("city")
    if not target_city_raw:
        raise ServiceError("profile_city_missing", "set your city in your profile, or pass a city")
    target_city = canonical_city(conn, target_city_raw)
    if target_city is None:
        raise ServiceError(
            "invalid_city",
            f"we do not deliver to {target_city_raw!r}",
            supported_cities=known_cities(conn),
        )
    origin = user_origin(conn, profile)
    if origin is None:
        raise ServiceError("profile_location_missing", "set your city or location in your profile")

    rules = rules_for(profile)
    clauses = ["city = ?", "(is_open = 1 OR ? = 1)", "rating >= ?"]
    params: list[Any] = [
        target_city,
        1 if include_closed else 0,
        min_rating if min_rating is not None else 0.0,
    ]
    if cuisine is not None:
        clauses.append("lower(cuisine) = lower(?)")
        params.append(cuisine)
    restaurants = conn.execute(
        f"SELECT * FROM restaurants WHERE {' AND '.join(clauses)}",
        tuple(params),
    ).fetchall()
    dishes_by_restaurant: dict[str, list[sqlite3.Row]] = {}
    for dish in conn.execute(
        "SELECT d.* FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.city = ?",
        (target_city,),
    ):
        dishes_by_restaurant.setdefault(dish["restaurant_id"], []).append(dish)

    results: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for rest in restaurants:
        distance = haversine_km(origin[0], origin[1], rest["lat"], rest["lng"])
        if max_distance_km is not None and distance > max_distance_km:
            continue
        travel = travel_minutes(distance, speed_kmph)
        matches: list[dict[str, Any]] = []
        for dish in dishes_by_restaurant.get(rest["id"], []):
            if dish_block_reason(dish, rules):
                continue
            if veg_only and dish["veg_type"] != "veg":
                continue
            if max_dish_price is not None and dish["price"] > max_dish_price:
                continue
            if min_spice is not None and dish["spice_level"] < min_spice:
                continue
            eta = dish["prep_minutes"] + travel
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            matches.append(_dish_summary(dish, eta))
        if not matches:
            continue
        best_eta = min(m["eta_minutes"] for m in matches)
        cheapest = min(matches, key=lambda m: (m["price"], m["eta_minutes"], m["id"]))
        entry = _restaurant_public(rest)
        entry.update(
            {
                "distance_km": round(distance, 2),
                "travel_minutes": travel,
                "matching_dishes": len(matches),
                "best_eta_minutes": best_eta,
                "cheapest_match": cheapest,
            }
        )
        results.append(((best_eta, -rest["rating"], rest["id"]), entry))

    results.sort(key=lambda pair: pair[0])
    limited = [entry for _, entry in results[: max(1, min(limit, 25))]]
    return {"city": target_city, "count": len(limited), "restaurants": limited}


def _dish_summary(dish: sqlite3.Row, eta: int) -> dict[str, Any]:
    return {
        "id": dish["id"],
        "name": dish["name"],
        "veg_type": dish["veg_type"],
        "jain_friendly": bool(dish["jain_friendly"]),
        "spice_level": dish["spice_level"],
        "allergens": json.loads(dish["allergens"]),
        "price": dish["price"],
        "prep_minutes": dish["prep_minutes"],
        "rating": dish["rating"],
        "eta_minutes": eta,
    }


def get_menu(
    conn: sqlite3.Connection,
    profile: dict[str, Any],
    *,
    speed_kmph: float,
    restaurant_id: str,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_eta_minutes: int | None = None,
) -> dict[str, Any]:
    rest = get_restaurant(conn, restaurant_id)
    origin = user_origin(conn, profile)
    if origin is None:
        raise ServiceError("profile_location_missing", "set your city or location in your profile")
    travel = travel_minutes(haversine_km(origin[0], origin[1], rest["lat"], rest["lng"]), speed_kmph)
    rules = rules_for(profile)

    dishes: list[dict[str, Any]] = []
    hidden_by_diet = 0
    hidden_by_allergen = 0
    for dish in conn.execute(
        "SELECT * FROM dishes WHERE restaurant_id = ? ORDER BY price, id", (restaurant_id,)
    ):
        reason = dish_block_reason(dish, rules)
        if reason == "allergen":
            hidden_by_allergen += 1
            continue
        if reason == "diet":
            hidden_by_diet += 1
            continue
        if max_price is not None and dish["price"] > max_price:
            continue
        if min_spice is not None and dish["spice_level"] < min_spice:
            continue
        eta = dish["prep_minutes"] + travel
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        dishes.append(_dish_summary(dish, eta))

    return {
        "restaurant": _restaurant_public(rest),
        "travel_minutes": travel,
        "hidden_by_diet": hidden_by_diet,
        "hidden_by_allergen": hidden_by_allergen,
        "count": len(dishes),
        "dishes": dishes,
    }
