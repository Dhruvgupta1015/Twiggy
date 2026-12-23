"""Load the Twiggy catalogue (restaurants and dishes) from the dataset.

Seeding is an UPSERT: rows are inserted or updated by their primary key. It never
drops tables, so user accounts, carts and orders survive every re-seed and every
restart. Running it twice gives the same result.

Usage:  python -m app.seed
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.db import connect, init_schema, transaction

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000


class SeedError(RuntimeError):
    pass


def _load(data_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    restaurants_path = data_dir / "restaurants.json"
    dishes_path = data_dir / "dishes.json"
    if not restaurants_path.exists() or not dishes_path.exists():
        raise SeedError(f"dataset files missing in {data_dir}")
    restaurants = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes = json.loads(dishes_path.read_text(encoding="utf-8"))
    if len(restaurants) != EXPECTED_RESTAURANTS or len(dishes) != EXPECTED_DISHES:
        raise SeedError(
            f"unexpected dataset size: {len(restaurants)} restaurants, {len(dishes)} dishes"
        )
    return restaurants, dishes


def seed_catalog(conn: sqlite3.Connection, data_dir: Path) -> tuple[int, int]:
    restaurants, dishes = _load(data_dir)
    restaurant_ids = {r["id"] for r in restaurants}
    for dish in dishes:
        if dish["restaurant_id"] not in restaurant_ids:
            raise SeedError(f"dish {dish['id']} points to unknown restaurant {dish['restaurant_id']}")

    with transaction(conn):
        conn.executemany(
            """
            INSERT INTO restaurants (id, name, city, cuisine, description, lat, lng,
                                     rating, open_hours, is_open, price_band)
            VALUES (:id, :name, :city, :cuisine, :description, :lat, :lng,
                    :rating, :open_hours, :is_open, :price_band)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name, city = excluded.city, cuisine = excluded.cuisine,
                description = excluded.description, lat = excluded.lat, lng = excluded.lng,
                rating = excluded.rating, open_hours = excluded.open_hours,
                is_open = excluded.is_open, price_band = excluded.price_band
            """,
            [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "city": r["city"],
                    "cuisine": r["cuisine"],
                    "description": r["description"],
                    "lat": float(r["lat"]),
                    "lng": float(r["lng"]),
                    "rating": float(r["rating"]),
                    "open_hours": r["open_hours"],
                    "is_open": 1 if r["is_open"] else 0,
                    "price_band": int(r["price_band"]),
                }
                for r in restaurants
            ],
        )
        conn.executemany(
            """
            INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, spice_level,
                                allergens, price, prep_minutes, rating)
            VALUES (:id, :restaurant_id, :name, :veg_type, :jain_friendly, :spice_level,
                    :allergens, :price, :prep_minutes, :rating)
            ON CONFLICT(id) DO UPDATE SET
                restaurant_id = excluded.restaurant_id, name = excluded.name,
                veg_type = excluded.veg_type, jain_friendly = excluded.jain_friendly,
                spice_level = excluded.spice_level, allergens = excluded.allergens,
                price = excluded.price, prep_minutes = excluded.prep_minutes,
                rating = excluded.rating
            """,
            [
                {
                    "id": d["id"],
                    "restaurant_id": d["restaurant_id"],
                    "name": d["name"],
                    "veg_type": d["veg_type"],
                    "jain_friendly": 1 if d["jain_friendly"] else 0,
                    "spice_level": int(d["spice_level"]),
                    "allergens": json.dumps(sorted(d["allergens"])),
                    "price": int(d["price"]),
                    "prep_minutes": int(d["prep_minutes"]),
                    "rating": float(d["rating"]),
                }
                for d in dishes
            ],
        )
    return len(restaurants), len(dishes)


def ensure_catalog(db_path: str, data_dir: Path) -> tuple[int, int]:
    conn = connect(db_path)
    try:
        init_schema(conn)
        return seed_catalog(conn, data_dir)
    finally:
        conn.close()


def main() -> None:
    settings = get_settings()
    restaurants, dishes = ensure_catalog(settings.database_path, settings.data_dir)
    print(f"seeded {restaurants} restaurants, {dishes} dishes")


if __name__ == "__main__":
    main()
