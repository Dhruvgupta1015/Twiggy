"""SQLite connection handling and schema.

Transactions are explicit (BEGIN IMMEDIATE ... COMMIT) so that multi-step
writes, such as placing an order, are atomic. Foreign keys are enforced.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    city        TEXT NOT NULL,
    cuisine     TEXT NOT NULL,
    description TEXT NOT NULL,
    lat         REAL NOT NULL,
    lng         REAL NOT NULL,
    rating      REAL NOT NULL,
    open_hours  TEXT NOT NULL,
    is_open     INTEGER NOT NULL CHECK (is_open IN (0, 1)),
    price_band  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
    id              TEXT PRIMARY KEY,
    restaurant_id   TEXT NOT NULL REFERENCES restaurants(id),
    name            TEXT NOT NULL,
    veg_type        TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly   INTEGER NOT NULL CHECK (jain_friendly IN (0, 1)),
    spice_level     INTEGER NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
    allergens       TEXT NOT NULL,
    price           INTEGER NOT NULL CHECK (price >= 0),
    prep_minutes    INTEGER NOT NULL CHECK (prep_minutes >= 0),
    rating          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    name          TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id        TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    address        TEXT,
    city           TEXT,
    lat            REAL,
    lng            REAL,
    diet           TEXT NOT NULL CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens      TEXT NOT NULL DEFAULT '[]',
    default_budget INTEGER NOT NULL CHECK (default_budget >= 0),
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS carts (
    user_id    TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id  TEXT NOT NULL REFERENCES dishes(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (user_id, dish_id)
);

CREATE TABLE IF NOT EXISTS groups (
    id            TEXT PRIMARY KEY,
    host_user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash     TEXT NOT NULL UNIQUE,
    restaurant_id TEXT REFERENCES restaurants(id),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    group_id  TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    joined_at TEXT NOT NULL,
    PRIMARY KEY (group_id, user_id)
);

CREATE TABLE IF NOT EXISTS group_cart_items (
    group_id         TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    dish_id          TEXT NOT NULL REFERENCES dishes(id),
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    added_by_user_id TEXT NOT NULL REFERENCES users(id),
    PRIMARY KEY (group_id, dish_id)
);

CREATE TABLE IF NOT EXISTS confirmations (
    id                 TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_fingerprint   TEXT NOT NULL,
    subtotal           INTEGER NOT NULL,
    eta_minutes        INTEGER NOT NULL,
    restaurant_id      TEXT NOT NULL REFERENCES restaurants(id),
    created_at         TEXT NOT NULL,
    expires_at         TEXT NOT NULL,
    used_at            TEXT,
    turn_id            TEXT,
    group_id           TEXT REFERENCES groups(id)
);

CREATE TABLE IF NOT EXISTS orders (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id     TEXT NOT NULL REFERENCES restaurants(id),
    subtotal          INTEGER NOT NULL,
    eta_minutes       INTEGER NOT NULL,
    placed_at         TEXT NOT NULL,
    cancelled_at      TEXT,
    group_id          TEXT REFERENCES groups(id),
    placed_by_user_id TEXT REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);

CREATE TABLE IF NOT EXISTS order_items (
    order_id   TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id    TEXT NOT NULL,
    dish_name  TEXT NOT NULL,
    unit_price INTEGER NOT NULL,
    quantity   INTEGER NOT NULL,
    prep_minutes INTEGER NOT NULL,
    allergens  TEXT NOT NULL,
    PRIMARY KEY (order_id, dish_id)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    turn_id         TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('user_text', 'assistant_text', 'tool_call', 'tool_result')),
    payload         TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_conversation ON chat_messages(user_id, conversation_id, id);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # Idempotent upgrades for databases created before group orders existed.
    _ensure_column(conn, "confirmations", "group_id", "TEXT REFERENCES groups(id)")
    _ensure_column(conn, "orders", "group_id", "TEXT REFERENCES groups(id)")
    _ensure_column(conn, "orders", "placed_by_user_id", "TEXT REFERENCES users(id)")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
