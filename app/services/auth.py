"""Accounts, profiles and bearer-token resolution."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from app.db import is_unique_violation, transaction
from app.errors import ServiceError
from app.models import EvalTokenIn, ProfileIn, SignupIn
from app.security import hash_password, hash_token, new_bearer_token, verify_password
from app.services.catalog import canonical_city, known_cities

_INVALID_LOGIN = "invalid email or password"


def _iso(now: datetime) -> str:
    return now.isoformat()


def _issue_token(conn: sqlite3.Connection, user_id: str, now: datetime) -> str:
    token = new_bearer_token()
    conn.execute(
        "INSERT INTO api_tokens (token_hash, user_id, created_at) VALUES (?, ?, ?)",
        (hash_token(token), user_id, _iso(now)),
    )
    return token


def signup(conn: sqlite3.Connection, data: SignupIn, now: datetime) -> str:
    user_id = str(uuid.uuid4())
    try:
        with transaction(conn):
            exists = conn.execute(
                "SELECT 1 FROM users WHERE LOWER(email) = LOWER(?)", (data.email,)
            ).fetchone()
            if exists:
                raise ServiceError("email_taken", "an account with this email already exists")
            conn.execute(
                "INSERT INTO users (id, email, password_hash, name, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, data.email, hash_password(data.password), data.name, _iso(now)),
            )
            conn.execute(
                """
                INSERT INTO profiles (user_id, diet, allergens, default_budget, updated_at)
                VALUES (?, 'nonveg', '[]', 500, ?)
                """,
                (user_id, _iso(now)),
            )
            return _issue_token(conn, user_id, now)
    except Exception as exc:
        if is_unique_violation(exc):
            raise ServiceError("email_taken", "an account with this email already exists") from None
        raise


def login(conn: sqlite3.Connection, email: str, password: str, now: datetime) -> str:
    row = conn.execute(
        "SELECT id, password_hash FROM users WHERE LOWER(email) = LOWER(?)", (email,)
    ).fetchone()
    # Always run one password check, so response time does not reveal whether the email exists.
    stored = row["password_hash"] if row else hash_password("dummy-password-for-timing")
    valid = verify_password(password, stored)
    if row is None or not valid:
        raise ServiceError("unauthorized", _INVALID_LOGIN)
    with transaction(conn):
        return _issue_token(conn, row["id"], now)


def user_id_for_token(conn: sqlite3.Connection, token: str) -> str | None:
    row = conn.execute(
        "SELECT user_id FROM api_tokens WHERE token_hash = ?", (hash_token(token),)
    ).fetchone()
    return row["user_id"] if row else None


def get_profile(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT u.id AS user_id, u.email, u.name, p.address, p.city, p.lat, p.lng,
               p.diet, p.allergens, p.default_budget
        FROM users u JOIN profiles p ON p.user_id = u.id
        WHERE u.id = ?
        """,
        (user_id,),
    ).fetchone()
    if row is None:
        raise ServiceError("not_found", "user not found")
    return {
        "user_id": row["user_id"],
        "email": row["email"],
        "name": row["name"],
        "address": row["address"],
        "city": row["city"],
        "lat": row["lat"],
        "lng": row["lng"],
        "diet": row["diet"],
        "allergens": json.loads(row["allergens"]),
        "default_budget": row["default_budget"],
    }


def _checked_city(conn: sqlite3.Connection, city: str | None) -> str | None:
    if city is None:
        return None
    canonical = canonical_city(conn, city)
    if canonical is None:
        raise ServiceError(
            "invalid_city",
            f"we do not deliver to {city!r}",
            supported_cities=known_cities(conn),
        )
    return canonical


def update_profile(conn: sqlite3.Connection, user_id: str, data: ProfileIn, now: datetime) -> dict[str, Any]:
    city = _checked_city(conn, data.city)
    with transaction(conn):
        conn.execute(
            """
            UPDATE profiles
            SET address = ?, city = ?, lat = ?, lng = ?, diet = ?, allergens = ?,
                default_budget = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (
                data.address,
                city,
                data.lat,
                data.lng,
                data.diet,
                json.dumps(data.allergens),
                data.default_budget,
                _iso(now),
                user_id,
            ),
        )
    return get_profile(conn, user_id)


def create_eval_user(conn: sqlite3.Connection, data: EvalTokenIn, now: datetime) -> str:
    city = _checked_city(conn, data.city)
    user_id = str(uuid.uuid4())
    email = f"eval-{user_id}@example.test"
    password = new_bearer_token()  # random, never shown; the token is the credential
    with transaction(conn):
        conn.execute(
            "INSERT INTO users (id, email, password_hash, name, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, email, hash_password(password), "Eval user", _iso(now)),
        )
        conn.execute(
            """
            INSERT INTO profiles (user_id, city, diet, allergens, default_budget, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, city, data.diet, json.dumps(data.allergens), data.budget, _iso(now)),
        )
        return _issue_token(conn, user_id, now)
