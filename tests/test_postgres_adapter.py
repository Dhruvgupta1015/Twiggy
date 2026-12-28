"""Tests for the thin SQLite/Postgres DB adapter."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone

import pytest

from app.db import (
    _CompatRow,
    _ensure_column,
    _split_sql_statements,
    _translate_sql_for_postgres,
    connect,
    init_schema,
    is_postgres_target,
)
from app.errors import ServiceError
from app.models import EvalTokenIn
from app.seed import ensure_catalog
from app.services import auth, cart, orders
from tests.conftest import DATA_DIR


def test_is_postgres_target() -> None:
    assert is_postgres_target("postgresql://user:pass@127.0.0.1:5433/db") is True
    assert is_postgres_target("postgres://user:pass@localhost/db") is True
    assert is_postgres_target("sqlite:///tmp/test.db") is False
    assert is_postgres_target("twiggy.db") is False
    assert is_postgres_target(":memory:") is False


def test_translate_sql_placeholders_and_quotes() -> None:
    # Positional ? outside quotes -> %s; ? inside single-quoted string untouched.
    sql = "SELECT * FROM users WHERE name = ? AND note = 'why?''s'"
    assert (
        _translate_sql_for_postgres(sql, has_params=True)
        == "SELECT * FROM users WHERE name = %s AND note = 'why?''s'"
    )

    # Named :param -> %(param)s, leaving Postgres ::type casts alone.
    named = "INSERT INTO t (a, b) VALUES (:id, :val::integer)"
    assert (
        _translate_sql_for_postgres(named, has_params=True)
        == "INSERT INTO t (a, b) VALUES (%(id)s, %(val)s::integer)"
    )

    # Literal % in LIKE escaped when params are bound.
    like_sql = "SELECT id FROM dishes WHERE restaurant_id = ? AND allergens LIKE '%peanut%'"
    assert (
        _translate_sql_for_postgres(like_sql, has_params=True)
        == "SELECT id FROM dishes WHERE restaurant_id = %s AND allergens LIKE '%%peanut%%'"
    )


def test_translate_insert_or_ignore_and_split_statements() -> None:
    sql = "INSERT OR IGNORE INTO group_members (group_id, user_id, joined_at) VALUES (?, ?, ?)"
    assert (
        _translate_sql_for_postgres(sql, has_params=True)
        == "INSERT INTO group_members (group_id, user_id, joined_at) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
    )

    script = "CREATE TABLE a (x TEXT); INSERT INTO a VALUES ('semi;colon'); -- comment;\nSELECT * FROM a;"
    assert _split_sql_statements(script) == [
        "CREATE TABLE a (x TEXT)",
        "INSERT INTO a VALUES ('semi;colon')",
        "-- comment;\nSELECT * FROM a",
    ]


def test_compat_row_supports_key_and_index_access() -> None:
    row = _CompatRow(["id", "name"], ["R001", "Dosa Hub"])
    assert row["id"] == "R001"
    assert row["name"] == "Dosa Hub"
    assert row[0] == "R001"
    assert row[1] == "Dosa Hub"


def test_settings_repr_hides_secrets_and_db_url() -> None:
    from tests.conftest import make_settings

    dummy_url = "postgresql://dummy_user:super_secret_pw@example.invalid:5432/twiggy"
    dummy_key = "DUMMY-KEY-SHOULD-NOT-APPEAR-IN-REPR"
    s = make_settings(
        DATA_DIR / "ignored.db",
        database_path=dummy_url,
        database_url=dummy_url,
        gemini_api_key=dummy_key,
    )
    rendered = repr(s)
    assert dummy_url not in rendered
    assert "super_secret_pw" not in rendered
    assert dummy_key not in rendered


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_postgres_single_use_confirmation_under_concurrency() -> None:
    url = os.environ["TEST_DATABASE_URL"]
    ensure_catalog(url, DATA_DIR)

    conn = connect(url)
    try:
        init_schema(conn)
        # Idempotent migration check via information_schema.columns.
        _ensure_column(conn, "orders", "group_id", "TEXT REFERENCES groups(id)")
        _ensure_column(conn, "confirmations", "group_id", "TEXT REFERENCES groups(id)")

        now = datetime.now(timezone.utc)
        token = auth.create_eval_user(
            conn,
            EvalTokenIn(diet="nonveg", allergens=[], city="Bengaluru", budget=2000),
            now,
        )
        user_id = auth.user_id_for_token(conn, token)
        assert user_id is not None
        profile = auth.get_profile(conn, user_id)

        dish = conn.execute(
            """
            SELECT d.id
            FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
            WHERE r.city = 'Bengaluru' AND r.is_open = 1
            LIMIT 1
            """
        ).fetchone()
        assert dish is not None

        cart.add_to_cart(conn, user_id, profile, 18.0, dish_id=dish["id"], quantity=1, replace_restaurant=False, now=now)
        preview = orders.preview_order(
            conn,
            user_id,
            profile,
            18.0,
            high_value_threshold=2000,
            ttl_seconds=600,
            acknowledge_over_budget=True,
            confirm_high_value=True,
            now=now,
        )
        assert preview["status"] == "ready"
        conf_id = preview["confirmation_id"]
    finally:
        conn.close()

    barrier = threading.Barrier(8)
    outcomes: list[str] = []
    lock = threading.Lock()

    def race() -> None:
        c = connect(url)
        try:
            barrier.wait()
            orders.place_order(c, user_id, profile, 18.0, 1.0, confirmation_id=conf_id, now=now)
            res = "ok"
        except ServiceError as exc:
            res = exc.code
        except Exception as exc:
            res = f"EXC:{type(exc).__name__}"
        finally:
            c.close()
        with lock:
            outcomes.append(res)

    threads = [threading.Thread(target=race) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert outcomes.count("ok") == 1, outcomes
    assert outcomes.count("confirmation_already_used") == 7, outcomes

    verify = connect(url)
    try:
        order_count = verify.execute("SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,)).fetchone()[0]
        assert order_count == 1
    finally:
        verify.close()
