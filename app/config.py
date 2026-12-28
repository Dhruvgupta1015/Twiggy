"""Runtime configuration, read from environment variables.

Secrets (GEMINI_API_KEY) are never given defaults and are never logged.
Settings are read when requested, so tests can override environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    database_path: str = field(repr=False)
    data_dir: Path
    gemini_api_key: str | None = field(repr=False)
    gemini_model: str
    cors_origins: tuple[str, ...]
    travel_speed_kmph: float
    sim_speed: float
    high_value_threshold: int
    confirmation_ttl_seconds: int
    enable_eval_token: bool
    genie_max_steps: int
    genie_history_limit: int
    rate_limit_per_minute: int = 20
    database_url: str | None = field(default=None, repr=False)

    @property
    def db_target(self) -> str:
        """Database connection target: DATABASE_URL when set, otherwise database_path."""
        return self.database_url or self.database_path


def get_settings() -> Settings:
    origins = tuple(
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if o.strip()
    )
    api_key = os.getenv("GEMINI_API_KEY") or None
    return Settings(
        database_path=os.getenv("DATABASE_PATH", str(ROOT_DIR / "twiggy.db")),
        data_dir=Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data"))),
        gemini_api_key=api_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        cors_origins=origins,
        # Average city speed used to turn distance into travel time (km/h).
        travel_speed_kmph=_float("TRAVEL_SPEED_KMPH", 18.0),
        # Order simulator speed. 1.0 = real time; larger values speed up the lifecycle.
        sim_speed=_float("SIM_SPEED", 1.0),
        # Orders above this subtotal (rupees) need explicit user confirmation.
        high_value_threshold=_int("HIGH_VALUE_THRESHOLD", 2000),
        confirmation_ttl_seconds=_int("CONFIRMATION_TTL_SECONDS", 600),
        enable_eval_token=_bool("ENABLE_EVAL_TOKEN", True),
        genie_max_steps=_int("GENIE_MAX_STEPS", 8),
        genie_history_limit=_int("GENIE_HISTORY_LIMIT", 30),
        # Per-process in-memory sliding-window cap per user on Genie chat and MCP tool calls.
        rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 20),
        database_url=os.getenv("DATABASE_URL") or None,
    )
