"""Database connection handling, schema, and thin SQLite/Postgres adapter.

SQLite is the default backend (local dev, eval runner, and default tests).
When a ``postgresql://`` or ``postgres://`` URL is passed to ``connect()``, a
thin psycopg v3 adapter is returned so services keep using one code path.

Transactions are explicit:
- SQLite uses ``BEGIN IMMEDIATE ... COMMIT``.
- Postgres uses ``BEGIN ... COMMIT``; row-level locks on ``UPDATE`` (e.g.
  consuming a confirmation with ``WHERE used_at IS NULL`` and checking
  ``rowcount == 1``) enforce atomic single-use guarantees.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

Connection = Any

SCHEMA_TEMPLATE = """
CREATE TABLE IF NOT EXISTS restaurants (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    city        TEXT NOT NULL,
    cuisine     TEXT NOT NULL,
    description TEXT NOT NULL,
    lat         {real_type} NOT NULL,
    lng         {real_type} NOT NULL,
    rating      {real_type} NOT NULL,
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
    rating          {real_type} NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         {email_def},
    password_hash TEXT NOT NULL,
    name          TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id        TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    address        TEXT,
    city           TEXT,
    lat            {real_type},
    lng            {real_type},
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
    order_id     TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id      TEXT NOT NULL,
    dish_name    TEXT NOT NULL,
    unit_price   INTEGER NOT NULL,
    quantity     INTEGER NOT NULL,
    prep_minutes INTEGER NOT NULL,
    allergens    TEXT NOT NULL,
    PRIMARY KEY (order_id, dish_id)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id              {chat_id_def},
    user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    turn_id         TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('user_text', 'assistant_text', 'tool_call', 'tool_result')),
    payload         TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_conversation ON chat_messages(user_id, conversation_id, id);
"""

# Kept exported for compatibility with SQLite callers/tests that inspect SCHEMA.
SCHEMA = SCHEMA_TEMPLATE.format(
    email_def="TEXT NOT NULL UNIQUE COLLATE NOCASE",
    chat_id_def="INTEGER PRIMARY KEY AUTOINCREMENT",
    real_type="REAL",
)

_POSTGRES_SCHEMA = (
    SCHEMA_TEMPLATE.format(
        email_def="TEXT NOT NULL",
        chat_id_def="BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
        real_type="DOUBLE PRECISION",
    )
    + "\nCREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users (LOWER(email));\n"
)

_INSERT_OR_IGNORE_RE = re.compile(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", re.IGNORECASE)
_NAMED_PARAM_RE = re.compile(r":([A-Za-z_][A-Za-z0-9_]*)")


def is_postgres_target(target: str) -> bool:
    return target.startswith(("postgresql://", "postgres://"))


def _sqlite_path(target: str) -> str:
    if target.startswith("sqlite:///"):
        return target[len("sqlite:///") :]
    if target.startswith("sqlite://"):
        return target[len("sqlite://") :]
    return target


def _translate_sql_for_postgres(sql: str, *, has_params: bool) -> str:
    """Translate SQLite-style SQL placeholders and INSERT OR IGNORE for psycopg v3.

    Tracks single/double quotes and SQL comments so ``?`` or ``:name`` inside
    string literals or comments are never rewritten.
    """
    out: list[str] = []
    i = 0
    n = len(sql)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False
    add_on_conflict = False

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        if in_line_comment:
            out.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            out.append(ch)
            if ch == "*" and nxt == "/":
                out.append(nxt)
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if in_single:
            if ch == "'" and nxt == "'":
                out.append("''")
                i += 2
                continue
            if ch == "'":
                in_single = False
            out.append("%%" if (ch == "%" and has_params) else ch)
            i += 1
            continue

        if in_double:
            if ch == '"' and nxt == '"':
                out.append('""')
                i += 2
                continue
            if ch == '"':
                in_double = False
            out.append("%%" if (ch == "%" and has_params) else ch)
            i += 1
            continue

        if ch == "-" and nxt == "-":
            out.append("--")
            in_line_comment = True
            i += 2
            continue

        if ch == "/" and nxt == "*":
            out.append("/*")
            in_block_comment = True
            i += 2
            continue

        if ch == "'":
            in_single = True
            out.append(ch)
            i += 1
            continue

        if ch == '"':
            in_double = True
            out.append(ch)
            i += 1
            continue

        if ch == "?":
            out.append("%s")
            i += 1
            continue

        if ch == ":" and nxt != ":":
            prev = sql[i - 1] if i > 0 else ""
            if prev != ":":
                m = _NAMED_PARAM_RE.match(sql, i)
                if m:
                    out.append(f"%({m.group(1)})s")
                    i = m.end()
                    continue

        if ch in ("I", "i"):
            m = _INSERT_OR_IGNORE_RE.match(sql, i)
            if m:
                out.append("INSERT INTO")
                add_on_conflict = True
                i = m.end()
                continue

        out.append(ch)
        i += 1

    translated = "".join(out)
    if add_on_conflict and "on conflict" not in translated.lower():
        stripped = translated.rstrip()
        if stripped.endswith(";"):
            translated = f"{stripped[:-1]} ON CONFLICT DO NOTHING;"
        else:
            translated = f"{stripped} ON CONFLICT DO NOTHING"
    return translated


def _split_sql_statements(script: str) -> list[str]:
    """Split a multi-statement SQL script on top-level semicolons (quote-aware)."""
    stmts: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(script)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = script[i]
        nxt = script[i + 1] if i + 1 < n else ""
        if in_line_comment:
            buf.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            buf.append(ch)
            if ch == "*" and nxt == "/":
                buf.append(nxt)
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_single:
            buf.append(ch)
            if ch == "'" and nxt == "'":
                buf.append(nxt)
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == '"' and nxt == '"':
                buf.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "-" and nxt == "-":
            buf.append("--")
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            buf.append("/*")
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class _CompatRow(dict):
    """Dict row that also supports integer positional access (like sqlite3.Row)."""

    __slots__ = ("_values",)

    def __init__(self, columns: Sequence[str], values: Sequence[Any]) -> None:
        super().__init__(zip(columns, values, strict=True))
        self._values = tuple(values)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _compat_row_factory(cursor: Any):
    columns = [desc.name for desc in (cursor.description or ())]

    def make_row(values: Sequence[Any]) -> _CompatRow:
        return _CompatRow(columns, values)

    return make_row


class PostgresConnection:
    """Thin adapter exposing the sqlite3 connection surface over psycopg v3."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    @property
    def is_postgres(self) -> bool:
        return True

    def execute(self, sql: str, params: Any = None) -> Any:
        has_params = params is not None and params != () and params != [] and params != {}
        translated = _translate_sql_for_postgres(sql, has_params=has_params)
        if has_params:
            return self._conn.execute(translated, params)
        return self._conn.execute(translated)

    def executemany(self, sql: str, seq_of_params: Iterable[Any]) -> Any:
        translated = _translate_sql_for_postgres(sql, has_params=True)
        with self._conn.cursor() as cur:
            cur.executemany(translated, list(seq_of_params))
            return cur

    def executescript(self, script: str) -> None:
        for stmt in _split_sql_statements(script):
            self.execute(stmt)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> PostgresConnection:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


def _is_postgres_conn(conn: Connection) -> bool:
    return isinstance(conn, PostgresConnection)


def is_unique_violation(exc: BaseException) -> bool:
    """Return True if ``exc`` is a unique-constraint violation on SQLite or Postgres."""
    if isinstance(exc, sqlite3.IntegrityError):
        return "unique" in str(exc).lower()
    mod = type(exc).__module__
    if type(exc).__name__ == "UniqueViolation" and mod.startswith("psycopg"):
        return True
    return False


def connect(target: str) -> Connection:
    """Open a database connection for a SQLite file path/URL or a Postgres URL."""
    if is_postgres_target(target):
        import psycopg

        # Disable prepared statements for Neon pooled endpoints (PgBouncer transaction mode).
        raw = psycopg.connect(
            target,
            autocommit=True,
            row_factory=_compat_row_factory,
            prepare_threshold=None,
        )
        return PostgresConnection(raw)

    path = _sqlite_path(target)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _ensure_column(conn: Connection, table: str, column: str, definition: str) -> None:
    if _is_postgres_conn(conn):
        existing = {
            row["column_name"]
            for row in conn.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = current_schema() AND table_name = ?
                """,
                (table,),
            ).fetchall()
        }
    else:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_schema(conn: Connection) -> None:
    if _is_postgres_conn(conn):
        conn.executescript(_POSTGRES_SCHEMA)
    else:
        conn.executescript(SCHEMA)
    # Idempotent upgrades for databases created before group orders existed.
    _ensure_column(conn, "confirmations", "group_id", "TEXT REFERENCES groups(id)")
    _ensure_column(conn, "orders", "group_id", "TEXT REFERENCES groups(id)")
    _ensure_column(conn, "orders", "placed_by_user_id", "TEXT REFERENCES users(id)")


@contextmanager
def transaction(conn: Connection) -> Iterator[Connection]:
    conn.execute("BEGIN" if _is_postgres_conn(conn) else "BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
