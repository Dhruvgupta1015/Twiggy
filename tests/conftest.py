"""Shared test fixtures. Every test gets its own temporary database and app instance.

By default tests run on SQLite. Set ``TEST_DATABASE_URL`` to a local
``postgresql://`` URL to run the suite against Postgres.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import ROOT_DIR, Settings
from app.db import connect, init_schema, is_postgres_target
from app.main import create_app

DATA_DIR = ROOT_DIR / "data"

_USER_TABLES = (
    "order_items, orders, confirmations, group_cart_items, group_members, "
    "groups, cart_items, carts, api_tokens, chat_messages, profiles, users"
)


def _test_pg_url() -> str | None:
    raw = os.getenv("TEST_DATABASE_URL", "").strip()
    return raw if raw and is_postgres_target(raw) else None


def _reset_postgres(url: str) -> None:
    conn = connect(url)
    try:
        init_schema(conn)
        conn.execute(f"TRUNCATE TABLE {_USER_TABLES} CASCADE")
    finally:
        conn.close()


def make_settings(db_path: Path, **overrides) -> Settings:
    pg_url = _test_pg_url()
    target = pg_url or str(db_path)
    values = dict(
        database_path=target,
        data_dir=DATA_DIR,
        gemini_api_key=None,
        gemini_model="test-model",
        cors_origins=("http://allowed.test",),
        travel_speed_kmph=18.0,
        sim_speed=1.0,
        high_value_threshold=2000,
        confirmation_ttl_seconds=600,
        enable_eval_token=True,
        genie_max_steps=8,
        genie_history_limit=30,
        database_url=pg_url,
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    pg_url = _test_pg_url()
    if pg_url:
        _reset_postgres(pg_url)
    return make_settings(tmp_path / "test.db")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def eval_user(client: TestClient, *, diet="nonveg", allergens=(), city="Bengaluru", budget=500) -> dict:
    """Create an eval user through the public endpoint and return its auth headers."""
    response = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": list(allergens), "city": city, "budget": budget},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}
