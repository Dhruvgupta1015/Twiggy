"""Shared test fixtures. Every test gets its own temporary database and app instance."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import ROOT_DIR, Settings
from app.main import create_app

DATA_DIR = ROOT_DIR / "data"


def make_settings(db_path: Path, **overrides) -> Settings:
    values = dict(
        database_path=str(db_path),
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
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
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
